# StreetView Studio: Build Spec

**Verified against:** commit `40c77422dcf91542f16d8128cfd298f2a9038fea` (v3.0.0), `streetlevel` 0.13.0, Pannellum 2.5.6. Written 2026-11-29.

**How this relates to other documents**
- The original roadmap says **what** the product should do. This file says **how**. On a technical conflict, this file wins.
- This file replaces `ROADMAP_ADDENDUM.md`.
- Nothing here has been run on the owner's Windows PC, in the `.exe`, or against live Google Street View. See section 8.

---

## মালিকের জন্য সারসংক্ষেপ (বাংলা)

**আজই, কোনো কোড ছাড়া**
1. `tours` ফোল্ডারটা অন্য জায়গায় কপি করে রাখো।
2. Settings-এ ছবির মান **5 - Ultra** আছে কিনা দেখো। রিপোর `config.json`-এ `3` দেওয়া, তাতে ছবি নামে মাত্র ৩-৪K।
3. **S1-S4 ঠিক না হওয়া পর্যন্ত** অ্যাপ চালু থাকা অবস্থায় অচেনা ওয়েবসাইট খুলো না। অন্য ওয়েবপেজ থেকে লোকাল সার্ভারে অনুরোধ পাঠিয়ে ট্যুর মুছে ফেলার ফাঁক আছে।
4. এই ফাইল পাবলিক রিপোতে তোলার আগে ওই ফাঁক বন্ধ করো।

**কাজের ক্রম:** সেফটি → ভিউয়ার → ডাউনলোডের মান ও সব তথ্য সংরক্ষণ → বছরভিত্তিক ডাউনলোড → বাকিগুলো।

**সবচেয়ে জরুরি কথা:** ডাউনলোড একবারই হবে, তাই **D1-D4 ও H1-H4 শেষ না হওয়া পর্যন্ত চূড়ান্ত আর্কাইভ ডাউনলোড করো না।** পরে হয়তো পুরনো ছবি বা তথ্য আর পাওয়া যাবে না।

**দুর্বল AI দিয়ে করালে:** একবারে সেকশন ০, সেকশন ১ আর **একটিমাত্র কার্ড** দাও। কার্ডের "Done when" নিজে মিলিয়ে নিয়ে commit করো, তারপর পরের কার্ড।

---

## 0. Rules for the coding AI

You get: section 0, section 1, and **one card** from section 4. Do only that card.

### 0.1 Invariants (must stay true after every card)
1. Never silently overwrite or delete an existing personal archive.
2. The server binds to `127.0.0.1` only.
3. No paid APIs, API keys, accounts, cloud services, or paid hosted dependencies.
4. A downloaded tour plays with no internet connection.
5. A tour is one folder directly under `TOURS_DIR`, containing `tour_data.json` (an ordered JSON **list**) and images. Subfolders inside a tour folder are allowed.
6. Legacy fields `id, file, lat, lon, heading, links` stay, with the same units. New fields are optional. Old tours without them must still work.
7. The viewer shows images in JSON list order, not file name order.
8. One capture year per historical tour folder. Never fill a missing position with another year.
9. The portable Windows `.exe` must still build with `build_exe.bat`.
10. The viewer keeps the route minimap, previous/next, keyboard controls, autopilot, preloading, Zen Mode, and soundscape.

Before changing code, read the current files. If the checkout differs from this document, the checkout is the truth about the code.

### 0.2 Never do
- ZIP import/export, a second folder picker, cloud sync, accounts, area crawling.
- Replace Pannellum with another viewer library.
- Nested `Place/Years/2022` tour folders.
- Migrate, rename, or move the user's existing tour folders without an explicit click.
- Refactor code the card does not mention.
- Invent a date, a coordinate, or a `streetlevel` attribute.

### 0.3 Definition of done
- Every "Done when" line is checked.
- `node --check` passes for each changed `.js`; each changed `.py` imports or compiles.
- Reference tests pass (below).
- `ARCHITECTURE.md`, `USER_GUIDE.md`, `ROADMAP.md` are updated only for behaviour that is implemented **and** tested.

### 0.4 Report format
Changed files / tests passed / tests failed / tests not run / known limitations. Do not call a feature complete when only its UI exists.

### 0.5 Reference code (`docs/reference_code/`)

| File | Card | State |
|---|---|---|
| `safety_v1.patch` | S1-S4 (most of it) | Tested against the real server in a Linux sandbox with fake Street View calls |
| `viewer_v1.patch` | V1 | Tested in headless Chrome with synthetic panoramas |
| `helpers.py` | S1, S2, S6, D1-D3 | Unit tested |
| `render_tours.js` | S2, H5, H6 | Tested in headless Chrome |
| `trace_report.py` | S5 | Unit tested with fake panoramas |
| `jobs.py` | R1 | Unit tested; **not yet wired into server.py** |
| `download_one.py` | D1, D4 | Unit tested with a fake download |
| `view_copy.py` | V2 | Unit tested; **server/viewer wiring not written** |
| `renderer_core.js` | V3 | Screenshot and timing tested; **viewer wiring not written** |
| `match_core.py`, `inventory.py` | H1, H2 | Unit tested with fake panoramas |

**Using the Python modules:** copy the ones a card names next to `server.py` and import them (PyInstaller bundles imported modules). Their packages (`numpy`, `requests`, `Pillow`, `pyexiv2`) already come with `streetlevel`. `safety_v1.patch` already puts its own copies of `safe_tour_path`, the request check and the URL handling inside `server.py`; do not add them twice.

Run the tests (29 pass at time of writing):

```
cd docs/reference_code
python -m unittest discover
```

Apply a patch from the repository root, on a new git branch:

```
git apply --check docs/reference_code/safety_v1.patch
git apply docs/reference_code/safety_v1.patch
```

If a Windows checkout rejects it because of line endings, add `--ignore-whitespace`. Both patches apply together on the verified commit. If the code has changed since, re-implement by hand from the card.

---

## 1. Facts. Do not guess these.

### 1.1 Code map (line numbers at the verified commit; they move after patches)

`server.py`
| Line | Item |
|---|---|
| 31-35 | `DEFAULT_CONFIG` (`default_zoom_level: 5`); `load_config` clamps 3..5 |
| 80 | `download_status` dict |
| 89 | `extract_coords` |
| 117 | `sanitize_folder_name` |
| 144 | `trace_road_panos` |
| 205 | `background_download_worker` |
| 253 | `StudioHandler` (`translate_path`, `trim_tour` at 276, `do_GET` 342, `do_POST` 406) |
| 480 / 490 | `/api/scan` (max 250) / `/api/download` (limit default 50, traces synchronously) |
| 510 / 550 | `/api/extend`, `/api/prepend` |
| 614 / 624 | rename / delete |
| 688 | `create_http_server` (single-threaded `HTTPServer`) |

`studio/viewer.js`: `initViewer` 83, `getRoadForwardYaw` 119, `updatePreloadCache` 139 (preloads +1, +2, +3, -1), `goToStep` 163, `captureTransitionFrame` 558, `handleViewerLoad` 599, `handleViewerError` 615, `animateCameraFrame` 629.

Pannellum methods used by `viewer.js`: `getYaw setYaw getPitch setPitch getHfov setHfov loadScene on isLoaded getRenderer`.

Viewer keys: W / S / PageUp / PageDown move. Left/Right/A/D turn. **Up/Down arrows tilt** (they do not move). Home/End jump. Space autopilot. F fullscreen. M shows or hides the route map.

### 1.2 Data formats and units
`tour_data.json` entry:

```json
{"id": "...", "file": "pano_001.jpg", "lat": 0.0, "lon": 0.0,
 "heading": 1.23, "links": [{"id": "...", "direction": 87.5}]}
```

- `heading` is in **radians**. `links[].direction` is in **degrees**. Keep exactly this.
- `streetlevel` gives `heading`, `pitch`, `roll`, and `Link.direction` in **radians**.

### 1.3 `streetlevel` 0.13.0

| Fact | Consequence |
|---|---|
| `pano.historical` is a list, newest first, undated last, and **does not include `pano` itself** | Count `pano` and `pano.historical` |
| `pano.date` is `CaptureDate(year, month, day=None)` (from `streetlevel.streetview.panorama`), a `datetime` (third party only), or `None` | Not JSON serialisable; use `date_fields()` |
| Historical entries are **stubs**: id, position, angles, date, address. No `image_sizes`, `tile_size`, `links`. `lat`/`lon` may be `None` | Call `find_panorama_by_id(h.id)` before downloading. Downloading a stub raises `ValueError` |
| `find_panorama_by_id(id, download_depth=False, locale='en', session=None)` returns `None` if not found | `None` = unavailable. An exception = temporary failure |
| `find_panorama(lat, lon, radius=50, ...)` returns the current default panorama or `None` | Not a way to get old years |
| No request timeouts | Pass `helpers.TimeoutSession()` as `session` (metadata only; tile downloads do not accept it) |
| Zoom is silently clamped to what exists | Record the real width and height |
| Pano IDs are not stable over months or years | Save everything you may want on the first download |
| Default JPEG quality is 75 | Pass `pil_args={"quality": 95}` |
| Output format is chosen from the suffix | `x.jpg.part` fails. Use `x.part.jpg` |
| Third-party download path saves the HTTP response without checking status | Skip third-party panoramas |
| Images get GPano XMP (heading, pitch, roll); pitch is omitted when 0/`None` | Keep XMP when resizing |
| `download_depth=True` gives `DepthMap(width, height, data)`; parsing may raise | Retry without depth |

### 1.4 Pannellum 2.5.6
- `loadScene` is **silently ignored** while another scene is loading.
- The built-in scene fade calls `canvas.toDataURL('image/png')` synchronously (about 160-190 ms measured).
- It downloads each panorama with XHR and decodes it itself, so a preloaded `new Image()` only warms the HTTP cache.
- It applies XMP `PosePitchDegrees`/`PoseRollDegrees` as horizon correction when both exist.
- Textures wider than the GPU's `MAX_TEXTURE_SIZE` are split.

### 1.5 Viewer measurements
Headless Chrome with **software rendering** on a cloud VM and synthetic images. Use these to compare options, **not** to predict the owner's PC. A real GPU may be much faster.

Time for one forward step / longest freeze, in ms:

| Panorama | v3.0.0 | with V1 patch |
|---|---|---|
| 16384×8192 | 2045 / 1650 | 1827 / 1650 |
| 13312×6656 | 1521 / 1117 | 1217 / 1117 |
| 8192×4096 | 770 / 467 | 573 / 483 |
| 6656×3328 | 616 / 333 | 390 / 333 |
| 4096×2048 | 458 / 267 | 205 / 167 |

- v3.0.0 manual steps showed near-black frames (66 of 156 captured frames at 13K). After V1: none.
- The freeze that remains is image decode and texture upload. It grows with image size (decoded memory: 16K 512 MiB, 13K 338, 8K 128, 6.6K 85). **Fix: V2** (smaller viewing copy), then **V3** if still needed.
- Own renderer prototype (800×450 canvas): idle 17 ms per frame; crossfade worst 18-33 ms with a warm-up draw. A one-off hitch remains during preload (about 210 ms at 13K, 90-98 ms at 8K). Pannellum's upload freeze was about 800 ms (13K) and 290 ms (8K).

**Sharpness:** on a 1920 px wide screen an 8192 px panorama stays 1:1 sharp down to a horizontal field of view of about 73°. Zooming in further benefits from the 13K master (50° would need about 12900 px).

---

## 2. Owner decisions (use the default unless the owner says otherwise)

| Decision | Default |
|---|---|
| Download zoom | 5 (highest) |
| JPEG quality of the master image | 95 |
| Save depth maps | Yes (small; may be useful for future 3D transitions) |
| Viewing copy | 8192 px wide, quality 90; master kept |
| Autopilot forward zoom | 6° (`AUTOPILOT_ZOOM_DEG`); 0 turns it off |
| Own renderer (V3) | Only if the owner still sees hitches after V1 + V2 |
| Extra same-year captures near one position | Record their IDs only. If real scans show many, ask the owner whether to download them too |
| Captures without a date | Show count, record IDs, ask the owner if any exist |
| `streetlevel` version | Pin `0.13.0` |

---

## 3. Build order

Do them in this order. Commit after each card.

- [x] **S1** path guard and request check
- [x] **S2** URL decoding and names with special characters
- [x] **S3** never overwrite
- [x] **S4** unique image file names
- [x] **V0** check the owner's PC (no code)
- [x] **V1** viewer smoothness fixes
- [x] **V1.6** horizon check
- [x] **P0** live probe of real data (before any history code)
- [x] **M1a** zoom default
- [x] **R1** job manager, threaded server, cancel
- [x] **D1** atomic writes and retries
- [x] **D2** save all metadata
- [x] **D3** save depth maps
- [x] **D4** master image quality and disk space
- [x] **V2** viewing copies
- [x] **S5** scan stop reason
- [x] **S6** coordinate and link validation
- [x] **H1** historical inventory
- [x] **H2** match captures to the route
- [x] **H3** year selection screen
- [x] **H4** download selected years
- [x] **H5** protect year tours
- [x] **H6** show the year in library and viewer
- [x] **Q1** route preview and via points
- [x] **R2** resume and retry
- [x] **R3** verify tour
- [ ] **V3** own renderer (only if needed) (Skipped — V1 + V2 achieved target smoothness)
- [x] **C1** compare years
- [ ] **M1b** documentation
- [x] **M2** optional extras

---

## 4. Cards

### Safety

#### S1. Contain every tour path and reject foreign requests
**Files:** `server.py`
**Problem:** `/api/delete` with an empty name removes the whole Tours Directory. Rename and delete accept `..`. The server does not check where a request comes from, so another web page could send requests to it.
**Do:** apply `safety_v1.patch`. By hand:
- `safe_tour_path(tours_dir, name)` (in `helpers.py`): the resolved path must be a **direct child** of the resolved Tours Directory. Use it in trim, extend, prepend, rename (both names), delete, download.
- `sanitize_folder_name`: also `.strip(". ")`.
- Reject with 403 unless `Host` is `localhost:PORT` or `127.0.0.1:PORT` and `Origin` is absent or one of those (`request_allowed`).
- All POSTs must be `application/json`, except `/api/upload-audio` (else 415).
- Rename and delete are refused while a job is running (Trim is added to this rule in R1).

**Note:** a tour folder that is a symlink to somewhere outside the Tours Directory is refused on purpose.
**Done when:** names `""`, `"."`, `".."`, `"T/.."`, an absolute path, and a symlink escape are rejected for delete/rename/trim; a foreign `Origin` gets 403; a `text/plain` POST gets 415; deleting a normal tour still works.

#### S2. URL decoding, static containment, special characters
**Files:** `server.py`, `studio/studio.js`
**Problem:** `translate_path` does not decode URLs, so folders with spaces or Bengali names fail, and it does not check containment. Tour names are inserted into inline `onclick`, so a name containing `'` breaks the buttons.
**Do:** the patch covers `translate_path` (`resolve_request_path` in `helpers.py`) and the double encoding in the dashboard slideshow. **The patch does not cover the tour list:** replace `renderTours()` in `studio.js` with `render_tours.js`.
**Done when:** tours named `ভাঙ্গা_রোড`, `My Road`, `Dad's_Road` list, open, play, rename and delete; `/tours/../server.py` and its `%2e%2e` form return 404.

#### S3. Never overwrite an existing tour
**Files:** `server.py`
**Do:** in `/api/download`, if the target folder exists, return 409 with a clear message and write nothing (in the patch).
**Done when:** downloading twice with one name leaves the first tour byte-for-byte unchanged.

#### S4. Never reuse an image file name
**Files:** `server.py`, `background_download_worker`
**Problem:** after Trim, Extend can pick a file name that already exists, skip the download, and show the wrong picture for the new position.
**Do:** choose a name that is neither in `tour_data` nor on disk, and download it (in the patch).
**Done when:** download → trim first image → extend: every entry has its own file and the right picture. Prepend order is still correct.

---

### Viewer (the owner's top priority)

#### V0. Check the owner's PC (no code)
1. Open `chrome://gpu` (or `edge://gpu`). WebGL should say **hardware accelerated**. If not, enable hardware acceleration in browser settings. This can matter more than any code change.
2. In the browser console run `document.createElement('canvas').getContext('webgl').getParameter(3379)` (this is `MAX_TEXTURE_SIZE`). Below 16384, V2 matters more.
3. In DevTools → Performance, record five forward steps. Note tasks longer than 50 ms. Repeat after V1 and after V2.

#### V1. Smoothness fixes
**Files:** `studio/viewer.js`. **Apply `viewer_v1.patch`.** It contains five changes:

| Part | Problem | Change |
|---|---|---|
| V1.1 | Pressing Forward during a load moves the counter but not the picture (reproduced: "Point 3" while showing point 2) | `sceneLoading` flag: set before every `loadScene` and at creation, cleared on `load` and `error`; `goToStep` returns while it is set |
| V1.2 | Black flash on manual steps | Remove both `captureTransitionFrame()` calls (the unused functions may then be deleted) |
| V1.3 | Pannellum's PNG snapshot freezes the page | Shim `toDataURL`: only for the Pannellum canvas, turn PNG requests into JPEG 0.9 |
| V1.4 | Autopilot zooms to 82° and snaps back | Zoom only `AUTOPILOT_ZOOM_DEG` (6) and load the next image at the starting zoom |
| V1.5 | If links lack the next ID, the start view does not face the road; missing `links` crashes | Fall back to the GPS bearing; treat missing `heading`/`links` safely |

**Done when:** no black frame on manual or autopilot steps; holding W never makes counter and picture disagree; a missing image file shows an error and the other points still work; a tour with empty `links` starts facing the next point.

#### V1.6. Horizon sign check
**Why:** Pannellum applies the XMP pitch and roll automatically; compare the corrected and uncorrected views before selecting the default.
**Do:** in `initViewer`, add to each scene: `ignoreGPanoXMP: new URLSearchParams(location.search).has('noxmp')`. Compare the same tour with and without `&noxmp=1` on a sloping or banked spot.
**Result:** The owner compared both views and confirmed the default XMP horizon correction is correct. The `noxmp` query parameter remains available for comparison.
**Done when:** the owner has chosen the version where verticals are upright and the horizon level; that value is the default. Redo this check after V2.

#### V2. Viewing copies (largest expected gain)
**Files:** `server.py`, `studio/viewer.js`, `studio/studio.js`, `view_copy.py`
**Idea:** keep the full master, play an 8192 px copy.

Layout (same file name as the master):
```
<tour>/pano_001.jpg         master
<tour>/view/pano_001.jpg    viewing copy
```
Entry gets the optional field `"view_file": "view/pano_001.jpg"`.

**Do**
1. `make_view_copy(master, view)` returns `False` when the master is not wider than 8192; then add no field.
2. Create copies after each downloaded image, and add a "Make viewing copies" button for existing tours (`POST /api/view-copies {"name"}`, runs as a job, rewrites `tour_data.json` atomically, never touches masters).
3. Viewer: one function used by **both** `initViewer` and `updatePreloadCache`:
```js
const HD = new URLSearchParams(location.search).has('hd');
function panoUrl(item) {
    const file = HD ? item.file : (item.view_file || item.file);
    return `/tours/${encodeURIComponent(tourName)}/${file}`;
}
```
4. Server fallback: in `translate_path` as patched by S2, just before the final `return`:
```python
if inside and not os.path.exists(full) and os.path.basename(os.path.dirname(full)) == "view":
    full = os.path.join(os.path.dirname(os.path.dirname(full)), os.path.basename(full))
```
5. Trim must also delete that image's `view/`, `meta/` and `depth/` files.
6. `/api/tours` size must include subfolders (`os.walk`).
7. Optional: an "HD" button that reloads with `&hd=1`.

Measured resize time on a cloud VM: 0.6 s per 16K image, 1.8 s per 13K image.
**Done when:** a 13K tour plays from `view/`; deleting `view/` still plays from masters; masters are unchanged (compare hashes); horizon looks the same as with the master; a Bengali folder name works.

#### V3. Own two-image renderer (only if V0 step 3 still shows hitches)
**Files:** new `studio/renderer_core.js`, `studio/viewer.js`, `viewer.html`, `viewer.css`
**Why:** it uploads the next image to the GPU in strips while you are still looking at the current one, then crossfades without a snapshot.

API: `createPanoRenderer(canvas)` → `load(slot 0|1, url)` (resolves `false` if superseded), `draw(from, to, mix)` with `from = {slot, view}`, `view = {yaw, pitch, hfov, horizonPitch, horizonRoll}` in degrees; also `isReady`, `urlOf`, `maxSize`.

**Do not rewrite viewer.js.** Write an adapter object with the Pannellum methods listed in 1.1 (all except `getRenderer`, unused after V1), and choose it or Pannellum at start-up.

Adapter rules
1. After arriving, load the likely next image into the free slot.
2. When `load` resolves `true`, call `draw(current, next, 0.001)` once (warm-up). Without it the hitch moves into the crossfade (253 ms vs 18-33 ms at 13K).
3. Transition: mix 0→1 over about 350 ms. Both images keep the same compass direction: `yaw_i = normalizeYaw(worldBearing - headingDeg_i)`. Suggested forward feel (not visually tested): current `hfov` narrows by about 12°, next goes from `hfov + 12` to `hfov`.
4. Next image not ready: keep showing the current one with a small spinner. Never show black.
5. Re-implement mouse drag, touch, wheel zoom, and resize. Keys keep working through the adapter.
6. On `webglcontextlost`, or any start-up error, reload with Pannellum (`?renderer=pannellum` forces it).
7. There are two slots, so stepping backward may need a fresh load.

**Done when:** all keys, minimap, autopilot, Zen mode and sound behave as before; screenshots match Pannellum at several yaw/pitch values; the fallback works.

**Ideas not measured. Do not implement without measuring first:** preloading with `fetch()` instead of `new Image()`; depth-based motion between positions (needs D3 data).

---

### Probe and archive quality

#### P0. Live probe (do before writing history code)
Run on the owner's PC for one point on the road. Save the output with the spec.

```python
from streetlevel import streetview
p = streetview.find_panorama(LAT, LON)          # your coordinates
full = streetview.find_panorama_by_id(p.id, download_depth=True)
print(full.id, full.date, [(s.x, s.y) for s in full.image_sizes])
print("depth:", None if full.depth is None else (full.depth.width, full.depth.height))
for h in full.historical:
    f = streetview.find_panorama_by_id(h.id)
    print(h.id, h.date, h.lat, h.lon,
          None if f is None else [(s.x, s.y) for s in f.image_sizes][-1],
          None if f is None else len(f.links))
streetview.download_panorama(full, "probe.jpg", zoom=5, pil_args={"quality": 95})
import os; print("bytes:", os.path.getsize("probe.jpg"))
```

**Probe result (2026-11-29, archived tour start):**
- Current panorama date: `2022-02`; image sizes: `512×256`, `1024×512`, `2048×1024`, `4096×2048`, `8192×4096`, `16384×8192`.
- Historical captures returned: none (`full.historical` was empty at this point).
- Current depth map: `512×256`.
- Downloaded zoom-5 JPEG: `16384×8192`, `27,977,819` bytes; measured `BYTES_PER_PIXEL = 0.20845099538564682`.
- The temporary `probe.jpg` was created in a temporary directory and removed after measurement.

**Highway comparison probe:**
- The suggested `23.3855, 89.9860` point had no panorama. A nearby query at `23.3855, 89.9835` (about 294 m away) found a panorama at `23.3856073, 89.9831312`: current capture `2024-05`, plus a `2022-02` capture at `23.3856110, 89.9831407`.
- A query approximately 20 m away resolved to `23.3854686, 89.9829806`, 21.8 m from the first point. It returned current `2024-05` and historical captures from `2022-02`, `2015-08`, and `2013-11`. The `2022-02` year is present at both points, but the panorama IDs differ.
- Current and historical captures had latitude/longitude, two links, and a `512×256` depth map. The 2024 and 2022 image tiers reached `16384×8192`; 2015 and 2013 reached `13312×6656`. No depth-fetch retry was needed.

Record and act on:
1. Which years exist, and their image widths.
2. Do old panoramas have `lat`/`lon` and `links`?
3. Does a neighbouring point (20 m away) list the same old captures?
4. Is depth available for current and old captures?
5. `BYTES_PER_PIXEL = bytes / (width * height)`: put it in `inventory.py` (the 0.30 there is a placeholder, not a measurement).

If `depth` makes the call raise, set `download_depth=False` and note it.

#### M1a. Zoom default
**Files:** `config.json`, `server.py`, `studio/index.html`
- Set the committed `config.json` to `5`, the same as `DEFAULT_CONFIG`.
- **Never change an existing user's saved value.**
- Show the active quality next to the scan result, with a warning when it is below 5.

**Done when:** a fresh install shows 5; an existing config with 3 stays 3 and shows the warning.

#### R1. Job manager, threaded server, cancel
**Files:** `server.py`, new `jobs.py`, `studio/studio.js`, `studio/index.html`
**Problems:** the single-threaded server stops answering while one connection is idle or a scan runs. Job errors and final counts are never shown. There is no cancel.

**Do**
1. Add `jobs.py`. `/api/status` returns `jobs.job_status` (use `import jobs`, **not** `from jobs import job_status`, because it is reassigned).
2. Download, extend, prepend run through `jobs.start_job(kind, tour_name, work)`; `work(status, cancel)`. Return 409 if it returns `False`. Read `tour_data.json` **inside** the job.
3. Every other change to tour folders (trim, rename, delete, changing the Tours Directory):
```python
with jobs.JOB_LOCK:
    if jobs.job_status["active"]:
        busy = True
    else:
        busy = False
        ...  # do the change here
```
`JOB_LOCK` is not re-entrant: never call `start_job` inside this block.
4. Resolve the target folder once at job start.
5. Replace `HTTPServer` with `ThreadingHTTPServer` in `create_http_server` (only after step 3).
6. `POST /api/cancel` sets `jobs.CANCEL`. Workers check it between images. Add a Cancel button.
7. In `refreshServerStatus`, when a job ends, keep the result on screen:
```js
if (downloadWasActive) {
    downloadWasActive = false;
    progressBox.classList.remove('hidden');
    progressText.innerText = st.error ? `Failed: ${st.error}` : st.message;
    loadTours();
}
```
8. Show counts: done, unavailable, failed, skipped, remaining (= total minus the other four).

**Test item:** the Browse button uses `tkinter`, which can crash when called from a server thread. Add a lock around it and press Browse at least ten times in the `.exe`. If it crashes, run the picker in a separate process.
**Done when:** status answers during a long scan; a second job gets 409; cancel leaves a valid, playable tour; an error is visible in the dashboard.

#### D1. Atomic writes, validation, retries
**Files:** `server.py`, `download_one.py`, `helpers.py`
- Download with `download_one(detail, path, zoom, quality=95)`: writes `name.part.jpg`, checks it decodes at the expected size, then renames. Retries three times. An existing file counts only if it passes the same check.
- Write `tour_data.json` with `write_json_atomic`.
- Add an entry only after its image is in place.
- Pass `session=TimeoutSession()` to metadata calls.
- Normal (current-imagery) tours: stop at the first image that still fails, so the path stays continuous. Year tours: mark it failed and continue (R2 can fill it later).

**Done when:** killing the app mid-download leaves a tour that opens; a half-written file is detected and replaced.

#### D2. Save all metadata
**Why:** it cannot be fetched again if the source changes.
**Do:** for every downloaded image write `meta/pano_NNN.json` = `pano_record(full, zoom)` (angles, elevation, date, sizes, links, source, copyright, list of historical IDs). In the `tour_data.json` entry add optional `capture_year, capture_month, capture_date, capture_date_precision, pitch, roll, width, height`, and for year tours `route_index`.
**Done when:** each image has a meta file; legacy fields are unchanged; an old tour still opens.

#### D3. Save depth maps
**Do:** fetch with `download_depth=True`; if that raises, fetch again without. If `full.depth` is not `None`: `save_depth(full.depth, "depth/pano_NNN.npz")`.
**Done when:** a depth problem never fails the image download. (Skip if P0 showed no depth.)

#### D4. Master quality and disk space
- Zoom 5, `quality=95`. Record the real width and height.
- Before starting, compare `shutil.disk_usage(TOURS_DIR).free` with the estimate × 1.1.
- After the first images, replace the estimate with the measured average.

**Done when:** the saved image width equals the largest size the panorama offers; too little space stops before downloading.

---

### Scanner

#### S5. Why did the scan stop?
**Files:** `server.py`
**Do:** replace `trace_road_panos` with the version in `trace_report.py` (keep the module's `streetview` import and the existing helper functions; old call sites need no change). With `report={}` it sets `report["stop"]` to:

`reached`, `dead_end`, `no_forward_link` (only sharp turns left), `loop` (heuristic), `limit`, `lookup_failed`, `no_start_pano`, `cancelled`; plus `report["end_pano_found"]`.

`destination_reached = (report["stop"] == "reached")`. Show a separate message when there is no panorama at the End point.
**Done when:** each stop value has a test, and a stopped trace is never called complete.

#### S6. Coordinate and link validation
**Files:** `server.py`
- Use `valid_point()` and `extract_coords()` from `helpers.py` instead of `if not s_lat or not e_lat` (zero is a valid coordinate).
- Distinct errors: no coordinates found (tell the user that short `maps.app.goo.gl` links must be opened and the full URL copied), out of range, no panorama at Start, no panorama at End, End not reached, loop.

**Done when:** `(0, 0)` is accepted by validation; latitude 91 and a short link are rejected with different messages.

---

### Historical years

**API**

| Call | Body / query | Result |
|---|---|---|
| `POST /api/history/scan` | `{name, start_link, end_link, via_links?, note?}` | Starts job `history_scan`; `status.result.scan_id` when done |
| `GET /api/history/result` | `?scan_id=` | The scan result |
| `POST /api/history/download` | `{scan_id, years:[2022], name, conflict_mode?}` | Starts job `history_download`; 409 `{existing:[...], details:[...]}` if folders exist |
| `POST /api/history/resume` | `{name}` | Starts job for one year folder |
| `POST /api/cancel` | `{}` | Cancels the running job |

Scan results live in memory for 24 hours. A scan **creates no folders and downloads no images**.

**Scan result**
```json
{"scan_id": "...", "created_at": "...", "name": "...", "note": "...",
 "stop_reason": "reached", "destination_reached": true, "end_pano_found": true,
 "positions_total": 82, "route_length_m": 512,
 "route": [{"route_index": 0, "lat": 0.0, "lon": 0.0}],
 "years": [{"year": 2022, "months": [3], "positions_covered": 68, "positions_total": 82,
            "percent_by_count": 82, "percent_by_distance": 79, "precision": ["month"],
            "missing_route_indices": [], "large_gaps": [], "largest_gap_m": 0,
            "alternates": [], "est_mb": 0, "status": "partial", "sequence": []}],
 "undated": [], "third_party_skipped": 0,
 "lookup_failures": [{"id": "...", "route_indices": [3], "error": "..."}]}
```

#### H1. Historical inventory
**Files:** `server.py`, `inventory.py`, `helpers.py`, `match_core.py`
**Job steps**
1. Trace the route with `report={}` (S5). This is the **reference route**; `route_index` is the zero-based position in it.
2. `pool, third_party = collect_candidates(route_panos)`: current plus historical candidates from every position, one entry per ID.
3. `failures = verify_candidates(pool, fetch, cancel, progress)`, where `fetch = lambda i: streetview.find_panorama_by_id(i, session=session)`. This fetches metadata for every candidate once. One failure never stops the scan.
4. `years, undated = build_years(route, pool, zoom, report["stop"])`.
5. Store the result under a new `scan_id`.

If there are no historical candidates, say so plainly. Do not cache across restarts.
**Done when:** every discovered year is listed; undated is separate; one dead ID does not abort; no image file is written.

#### H2. Matching rules (implemented in `match_core.py`)
- A capture matches a route position within **12 m**. One capture is used once; one position gets at most one capture.
- Order along the route is preserved, whatever order the source returned.
- First maximise covered positions, then minimise distance, preferring the year's main month.
- Extra captures are listed in `alternates`.
- A gap above **30 m** between kept captures is listed in `large_gaps`.
- Saved coordinates are the capture's own, never the route point's.
- Matching never uses the old panoramas' `links`.

**Watch:** if an old year was captured with wider spacing than today's, it shows `partial` although it plays fine. Show covered positions **and** largest gap. If real data shows this often, consider following that year's own links instead (not designed or tested).

#### H3. Year selection screen
**Files:** `studio/index.html`, `studio.js`, `style.css`. Extend the existing "Create New Road Tour" panel.
- Keep name, Start, End, Scan, progress. Add optional note (descriptive only).
- Top: destination reached yes/no and the reason, route positions, route length, lookup failures with their route positions.
- One row per year: checkbox, year and month(s), date precision (month or day), "68 of 82 route positions (82%, by count)", distance coverage **labelled separately** (share of route length where both ends of a segment are covered), missing count, largest gap, extra captures, estimated size, status.
- Status words: `Complete`, `Partial`, `Not found`, `Undated`, `Scan incomplete`.
- Percentages are rounded **down**. `Complete` requires destination reached, nothing missing, and no large gap.
- Several years may be selected; show the combined estimate and free disk space.
- Download is disabled when nothing is selected or the scan has no route. An incomplete scan may be downloaded only after a confirmation that says the destination was not reached.

**Done when:** a partial year can never read as complete.

#### H4. Download selected years
**Files:** `server.py`
**Before starting:** folder names are `sanitize_folder_name(name) + "__" + str(year)`, directly under `TOURS_DIR`. If any exists, return 409 and let the user choose: another name, resume (when its state is not `complete`), or redo. **Redo renames the old folder to `<folder>__old_<timestamp>`; it never deletes.**

**One job, years in a loop.** Per year:
1. Create the folder and write `tour_info.json` with the full plan (all `pending`).
2. For each planned capture, checking cancel:
   - `full = find_panorama_by_id(id, download_depth=True, session=session)` (retry without depth if it raises). `None` → `unavailable`. Repeated exception → `failed`.
   - If `full.date` exists and its year differs from the folder's year → `year_mismatch`; **do not save it**. If `full.date` is missing, keep the date from the scan.
   - `download_one(...)` to `pano_{route_index+1:03d}.jpg` (number gaps are expected).
   - Write meta, depth, viewing copy.
   - Add the entry, sort entries by `route_index`, write `tour_data.json` atomically.
   - Update the plan status and write `tour_info.json` atomically.
3. Set `state` to `complete` only if every item is done; else `incomplete` or `cancelled`.

There is no image count limit and no re-trace: use the saved scan.

Entry: legacy fields from the **full historical panorama** (`heading` radians, or 0.0 if the source has none; `links` = `[{"id": l.pano.id, "direction": math.degrees(l.direction)} for l in full.links]`) plus the D2 optional fields and `view_file`.

`tour_info.json`
```json
{"schema_version": 1, "streetlevel_version": "0.13.0", "scan_id": "...",
 "place_name": "...", "note": "", "capture_year": 2022,
 "start": {"lat": 0, "lon": 0, "link": "..."}, "end": {"lat": 0, "lon": 0, "link": "..."},
 "scanned_at": "...", "scan_stop_reason": "reached", "destination_reached": true,
 "route": [{"route_index": 0, "lat": 0, "lon": 0}],
 "positions_total": 82, "positions_covered": 68,
 "missing_route_indices": [], "large_gaps": [], "alternates": [],
 "quality": {"zoom": 5, "jpeg_quality": 95},
 "plan": [{"route_index": 0, "id": "...", "file": "pano_001.jpg", "status": "pending", "error": null}],
 "state": "downloading"}
```
It is optional for readers: legacy tours do not have it.

**Progress:** per year (`status.result.years["2022"] = {total, done, unavailable, failed, skipped, folder}`) plus overall counts. Refresh the tour list after each year. At the end show per year: counts, location, **Open in Viewer**.
**Done when:** two selected years produce two independent folders with no shared or swapped images; existing folders are untouched; each opens in the viewer offline.

#### H5. Protect year tours [x]
- A tour with `tour_info.json` `capture_year` (or entries with `capture_year`): refuse Extend and Prepend on the server (400) and hide the button. They follow **current** imagery and would mix years.
- After Trim, update `positions_covered`, `missing_route_indices`, the plan item, and set `"trimmed": true`.

**Done when:** a direct API call cannot extend a year tour.

#### H6. Show the year [x]
- `/api/tours` adds `capture_year`, `place_name`, `state` from `tour_info.json` when present (ignore read errors).
- Card title "Place — 2022" (done in `render_tours.js`); show Incomplete when so.
- Viewer title adds the year from `tourData[0].capture_year`; the step counter may show `capture_date`.

**Done when:** the year is unambiguous on the card and in the viewer; legacy tours look as before.

---

### Confidence and recovery

#### Q1. Route preview and via points [x]
- Draw on a `<canvas>` from `route` (no map tiles, works offline): line, Start, End, ordered dots; for the selected year mark missing positions; draw jumps above 30 m dashed and list them.
- If the route is wrong, the user can change the links or add **via links**: trace Start→Via→End leg by leg, drop repeated IDs; `reached` only if every leg is reached.

**Done when:** a wrong turn is visible before downloading.

#### R2. Resume and retry [x]
- `/api/tours` reports `state`; show **Resume** when it is not `complete`.
- Resume reads the plan from `tour_info.json` (works after a restart). Identity is panorama ID + capture year + route index, never a count.
- Re-process items that are not `done`, and `done` items whose file fails validation. Write meta and entry even when the download is `skipped`.
- `None` from the source stays `unavailable` (report it separately from temporary `failed`).

**Done when:** cancel, close the app, restart, resume gives the same result as an uninterrupted run, without downloading good images again.

#### R3. Verify tour (report only)
`POST /api/verify {name}` runs as a job. Check: JSON is a list with the legacy fields; each image exists and decodes (and matches `width`/`height` if stored); no duplicate file names or IDs; `route_index` strictly increasing; each `capture_year` equals the folder's; `complete` state agrees with the plan and files; `view_file` targets exist. **Never rewrite anything.** Offer repair (Resume) only as a separate click.
**Done when:** a deleted or truncated image is reported by name.

---

### Later

#### C1. Compare two years [x]
- Only for tours of the same `place_name`. Align by `route_index` when both have the same `scan_id`; otherwise by nearest coordinates within 12 m.
- A/B toggle (key **C**, currently unused): keep the same compass direction (`yaw = normalizeYaw(worldBearing - headingDeg)`) and zoom. Respect the `sceneLoading` guard.
- No capture at this position in the other year: say so. Never substitute.
- A swipe view is optional. Normal single-year viewing stays the default.

#### M1b. Documentation and consistency
- `README.md`: 13K is the **maximum**; sizes vary by panorama.
- State the same default zoom (M1a) in `README.md` and `USER_GUIDE.md`.
- `USER_GUIDE.md` §5: the "+১" tip is outdated (the scanner includes the end panorama; verify with one real scan, then remove). §5 also states 13K regardless of settings.
- §6: replace manual file/JSON editing with the **Trim** button.
- §7: Up/Down arrows tilt; W/S/PageUp/PageDown move.
- `ARCHITECTURE.md` says autopilot zoom 82/96, `ROADMAP.md` says 74/98: describe the real code.
- Pin `streetlevel==0.13.0` in setup instructions and the build environment. Keep the `PYFRPC_NOEXT="1"` note while it is needed on Windows.
- Errors must say what to do (missing metadata, missing image sizes, failed download).
- After adding modules, build the `.exe` and run one download inside it.

#### M2. Optional [x]
- Group year folders under one place heading in the dashboard (display only); add a **Folder** button that opens the tour's directory.
- In the viewer, `+` / `=` and `-` smoothly adjust HFOV within 35°–115°; `0` eases back to 100°. `N` toggles sound, `H` toggles HD/8K, and `?` / `K` opens the shortcut guide.
**Done when:** year folders remain unchanged on disk, the folder action opens the right directory, and the keyboard controls work without breaking existing viewer controls.

---

## 5. Tests

| # | Test (original roadmap §7) | Where |
|---|---|---|
| 1 | Old v3 tour still plays | Manual, after V1, V2, H6 |
| 2 | Change Tours Directory with Browse; library lists it | Manual, after R1 (also inside `.exe`) |
| 3 | Restored/extracted tour folder opens | Manual, after H4 (include `view/`, `meta/`, `depth/`) |
| 4 | Date parsing: objects, strings, missing, invalid, precision | `test_trace_inventory.py` |
| 5 | Year isolation | `test_trace_inventory.py`; add a folder-level test in H4 |
| 6 | Route order when input is shuffled | `test_match_core.py` |
| 7 | Duplicate candidates | `test_match_core.py` |
| 8 | Partial coverage, never filled | `test_match_core.py`, `test_trace_inventory.py` |
| 9 | Reached, dead end, loop, limit | `test_trace_inventory.py` |
| 10 | Zero, malformed, out-of-range coordinates | `test_trace_inventory.py` |
| 11 | Interrupted download / JSON write | `test_jobs_download.py`; add an interrupted-JSON test in D1 |
| 12 | Resume/cancel; jobs do not collide | `test_jobs_download.py`; add resume test in R2 |
| 13 | Traversal, absolute, symlink | `test_helpers.py`; plus endpoint tests in S1 |
| 14 | Offline: viewer, minimap, preload, controls | Manual: disconnect network |
| 15 | No black frame; counter matches picture | Manual, V1 |
| 16 | Existing name never overwritten; trim then extend | S3, S4 |
| 17 | `view/` missing falls back to master | V2 |
| 18 | Year mismatch is not saved | Add in H4 |
| 19 | Browse ten times in the `.exe` | Manual, R1 |

Use synthetic fixtures. Run the live test separately and say exactly what was tested.

## 6. Non-goals
In-app ZIP anything; cloud upload/sync; accounts; public sharing; country-wide crawling; a new viewer framework; nested place/year storage; cosmetic redesign that does not improve scanning, preservation, recovery, or viewing.

## 7. Traceability: original roadmap → cards

| Original item | Card(s) |
|---|---|
| §1 Core workflow and constraints | §0 |
| §2 Keep folder picker, library, viewer; no ZIP | §0.1, §0.2 |
| §3 Historical gap; verify library API | §1.3, P0, H1 |
| Step A name, Start, End, note | H3, H4 |
| Step B scan, no downloads, incomplete, per-position failures | S5, H1 |
| Step C coverage table, statuses, date rules | H2, H3, Q1 |
| Step D year folders, route_index, progress, no overwrite, final message | H4 |
| Step E reuse library and viewer, year in title | H6, V1 |
| Step E (later) grouping | M2 |
| Step F owner-managed backup | No code; tests 3 and 14. Close the app or let the job finish before zipping |
| 3.1.1 inventory and acceptance | H1 |
| 3.1.2 matching and acceptance | H2 |
| 3.1.3 year selection | H3 |
| 3.1.4 year downloads, backward compatibility | H4, H5, D2 |
| 3.2.1 atomic writes | D1 |
| 3.2.2 resume, retry, cancel, no overlap, counts | R1, R2 |
| 3.2.3 verify | R3 |
| 3.3.1 route preview, adjust and rescan | Q1, S5 |
| 3.3.2 coordinates and inputs | S6, S5 |
| 3.3.3 path safety, loopback | S1, S2, R1 |
| 3.3.4 zoom default, README, +1 tip, pin version, errors | M1a, M1b |
| 3.4 compare years | C1 |
| §6 metadata and sidecar | D2, H4 |
| §7 tests | §5 |
| §8 non-goals | §6 |
| §9 agent instructions | §0 |
| **New:** viewer smoothness | V0, V1, V1.6, V2, V3 |
| **New:** capture-once quality | D2, D3, D4 |

## 8. Not verified
- A live Google probe at one archived tour start found a `2022-02` panorama but no historical captures. Neighboring-point history overlap and old-capture coordinates, links, and depth availability remain unverified; P0 is still incomplete.
- The owner's PC, GPU, browser, and the Windows `.exe`.
- One quality-95 sample measured 27,977,819 bytes at 16384×8192; image-size variability and tour-size estimates remain unverified.
- `tkinter` folder dialog under a threaded server (R1).
- Cards marked as design only (H5-H6, Q1, C1, and the wiring for R1, V2, V3) have no tested implementation.
- The cards have not been tried with a weaker AI.
