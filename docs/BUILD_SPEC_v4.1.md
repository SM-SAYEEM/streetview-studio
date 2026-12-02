# StreetView Studio — BUILD_SPEC for milestone v4.1.0

Status: ready for implementation · Written against `v4-dev` @ `df798146fe49302ba94a7f07ffa4122ff89763ca` (re-checked unchanged on 2026-12-02)
Audience: Gemini (Chief Architect) → GitHub Copilot (Builder). One card at a time. The owner only copy-pastes and checks.

---

## 0. মালিকের জন্য সংক্ষিপ্ত সারাংশ (বাংলা)

- এই ফাইলে **২৬টি কার্ড** আছে, ৭টি গ্রুপে। প্রতিটি কার্ডে আছে: কোন ফাইল, সমস্যা কী, কী করতে হবে, কী করা যাবে না, "শেষ হয়েছে" বলার শর্ত।
- **আগে G (ভিত্তি) কার্ডগুলো করুন**, তারপর A (ক্যাটালগ ও নিরাপদ ডিলিট), তারপর U (ডেস্কটপ UI), Y (নতুন বছর আপডেট), W (উইন্ডোজ কন্ট্রোল উইন্ডো ও মোবাইল), X (ঐচ্ছিক), শেষে Z (ডকুমেন্ট)।
- **v4-dev কোডে যে সমস্যাগুলো সত্যিই পাওয়া গেছে** (অনুমান নয়, কোড পড়ে ও চালিয়ে):
  1. `/api/delete` কোনো নিশ্চিতকরণ ছাড়াই যেকোনো ফোল্ডার মুছে দেয়, ট্যুর না হলেও।
  2. ভুল JSON পাঠালে সার্ভার সংযোগ ছেড়ে দেয় (কোনো উত্তর দেয় না)।
  3. `via` পয়েন্ট সেভ হয় না, তাই "নতুন বছর খুঁজুন" এ পুরনো রুট হুবহু আবার পাওয়া যায় না → সেভ করা `route[]` থেকে পয়েন্ট নমুনা নিয়ে সমাধান।
  4. `server.py` শুরুতেই `tkinter` ও ভারী প্যাকেজ (PIL, numpy, requests, streetlevel, pyexiv2) ইমপোর্ট করে → Termux-এ চলবে না।
  5. `/api/tours` সব এরর চুপচাপ গিলে ফেলে (`except Exception: pass`), ট্যুর লিস্ট থেকে উধাও হয়ে যায়।
  6. রেপোর টেস্টগুলো `docs/reference_code`-এর পুরনো কপি টেস্ট করে, আসল কোড নয়।
  7. ভিউয়ারের নিচের বাটন বার ৬৮০px চওড়া → ফোনে (৩২০–৬০০px) Back/Forward স্ক্রিনের বাইরে চলে যায় (মেপে দেখা গেছে)।
- **যা এখানে পরীক্ষা করা যায়নি** (§16): উইন্ডোজ `.exe`, কন্ট্রোল উইন্ডো (tkinter), আসল ফোন/Termux, লাইভ Google Street View, আসল GPU পারফরম্যান্স, Android WebView। এগুলো কার্ডের "Done-when"-এ আপনার চেক হিসেবে লেখা আছে।
- আপনার জন্য **৮টি সিদ্ধান্ত** (§3) — প্রতিটির ডিফল্ট দেওয়া আছে। না বললে ডিফল্টই চলবে।
- সবচেয়ে গুরুত্বপূর্ণ সুরক্ষা: ডিস্ক থেকে কিছু মুছতে হলে **সার্ভার নিজেই** `DELETE TOUR` লেখা যাচাই করে (শুধু বাটন নয়), আর "Offload" এর আগে ক্যাটালগ সেভ হয়েছে কিনা পড়ে নিশ্চিত হয়।

---

## 1. How to use this spec (workflow)

1. Gemini picks the **next unfinished card** in the order of §6 and sends Copilot: the card text (copy it verbatim), plus the "Rules for the coding AI" (§1.1), plus the named reference files from `docs/reference_v4_1/`.
2. Copilot implements **only that card**, runs the tests named in the card, and reports: files changed, tests run + result, anything it could not do.
3. Owner pastes the report back to Gemini. Gemini checks it against the card's **Done-when** list. Only then the next card.
4. Docs (`README.md`, `USER_GUIDE.md`, `ARCHITECTURE.md`) are updated **only** in card Z1, after behaviour is implemented and tested.

### 1.1 Rules for the coding AI (paste with every card)

1. Implement only the card you were given. Do not refactor, rename, reformat or "improve" anything else.
2. `docs/reference_v4_1/` holds **tested reference code**. Copy the module into the repo root (Python) or `studio/` (JS/CSS) exactly as named in the card, then wire it in. If you think the reference is wrong, say so and stop; do not silently rewrite it.
3. Standard library only for new Python modules, except where the card says otherwise. No new pip packages, no CDN links, no network calls from the browser, no paid or keyed services.
4. Never weaken an invariant in §4. If a task seems to need it, stop and ask.
5. Never use `innerHTML` with file names, place names, notes or any server text. Use `textContent` / `createElement`.
6. Every new `except` must name the exception types it handles. Do not add `except Exception: pass`.
7. After the change, run the named tests. A card is not done if any test fails or was skipped without a stated reason.
8. Keep Windows paths working (`os.path`, no hard-coded `/`), and never assume the console exists (the frozen exe has none).

### 1.2 Card format

`Files` · `Problem` · `Do` (numbered, in order) · `Don't` · `Done-when` (checkable). IDs: **G** groundwork, **A** archive catalog & safe removal, **U** dashboard UI, **Y** update/check new years, **W** Windows window & mobile, **X** extras (optional), **Z** wrap-up.

---

## 2. Facts verified on v4-dev (what the cards are built on)

Everything below was read in the code at `df79814` or reproduced by running the app in a sandbox with synthetic tours.

| # | Fact | Where | Consequence |
|---|------|-------|-------------|
| F1 | `/api/delete` runs `shutil.rmtree` on **any** direct child of TOURS_DIR (a non-tour folder too); no confirmation; only guard is "no active job". | `server.py` ~2558–2570 | Card A4 replaces it. |
| F2 | `do_POST` does `int(Content-Length)` and `json.loads(...)` with no guard; bad JSON, non-dict JSON, or a non-string `old_name` raises inside the handler → connection closed with no HTTP response. | `server.py` ~1960–1972, `/api/rename` ~2519 | Card G2. |
| F3 | `import tkinter as tk` / `from tkinter import filedialog` are at the top of `server.py` (lines 12, 15). Python on Termux has no tkinter → `python server.py` cannot start. | `server.py:12,15` | Card G3. |
| F4 | `PIL`, `streetlevel`, `download_one`, `view_copy` (→`pyexiv2`) are imported at top of `server.py`; `helpers.py` imports `numpy` and `requests` at top. | `server.py:19–35`, `helpers.py:8–9` | Card G3 (viewer-only without them). |
| F5 | `/api/tours` wraps each tour in `try: … except Exception: pass`, so **any** failure silently hides that tour. It also calls `tour_view_copy_flags`, which opens **every** master image with PIL, and walks every file for size, on **every** listing. | `server.py` ~1870–1925, 179–209 | A2 must not add per-tour cost or widen the swallow; G3 found this when PIL was missing (tours vanished). |
| F6 | `build_history_tour_info` hard-codes `"streetlevel_version": "0.13.0"` and `"schema_version": 1`; `via` points are **not** stored; `start.link`/`end.link` are stored from the client payload. | `server.py` 793–827 | Cards G1, Y1. |
| F7 | `/api/history/download`: if a target year folder exists and no `conflict_mode` is sent → HTTP 409 with `existing`; `conflict_mode` `redo_backup` or `resume` act on existing folders. | `server.py` ~2146–2262 | Y4: update mode must never send `conflict_mode`. |
| F8 | `/api/history/scan` takes `name`, `start_link`, `via_links[]`, `end_link`, `note`; results live in memory 24 h (`HISTORY_SCAN_RESULTS`). | `server.py` 2101–2144, 689–712 | Y2/Y3. |
| F9 | Tests exist only in `docs/reference_code/test_*.py`. Run from that folder they import the **docs copies** of `helpers/jobs/download_one`, not the live modules. Run against the live modules (via `discover -s tests -t .`, see G0) 7 of the 8 test files pass (61 tests); `test_trace_inventory.py` fails because it imports `trace_report`, which exists only in `docs/reference_code`. | `docs/reference_code/` | Card G0. |
| F10 | `build_exe.bat` builds with `--onefile --add-data "studio;studio"` and **no** `--noconsole` and no `--copy-metadata`. | `build_exe.bat` | Card W1. |
| F11 | `.card` has `backdrop-filter: blur(12px)`. In Chrome a `position:fixed` element inside it is positioned relative to the card, not the screen (reproduced). | `studio/style.css` | Menus and modals must be appended to `document.body` (U1, U5). |
| F12 | Viewer `#nav-controls` is 680 px wide, centred. At ≤680 px Back and Forward are off-screen (measured at 320, 360, 390 and 600 px); existing media query is at 640 px and does not fix it. Tap targets are 30–34 px high. In landscape phones the bar overlaps the route map and step minimap. | `studio/viewer.css` | Card W3 (measured before/after, see the card). |
| F13 | Existing per-card action handlers (`verifyTour`, `toggleViewCopies`, `resumeHistoryTour`, `openTourFolder`) only touch `button.disabled` and (verify) `button.closest('.tour-item')`. | `studio/studio.js` ~1200–1300 | Menu items can pass the `⋯` button as the "busy" element (U1). |
| F14 | After Verify finds a resumable problem the card text says "Use the separate Resume / Repair button". | `studio/studio.js` ~1190 | `Resume / Repair` must stay a **visible** button, not hidden in `⋯` (U1). |
| F15 | `/api/tours` does not return the route `note`, nor a `place_key`. | `server.py` ~1900 | Search by "route note" needs an additive `note` field (A2). |
| F16 | `request_allowed` requires `Host` = `localhost:<port>` or `127.0.0.1:<port>` and `Origin` (if present) to match. Server binds `127.0.0.1` only. | `helpers.py:20–25`, `server.py:2628–2634` | Keep. All new endpoints go through it. LAN sharing stays rejected. |
| F17 | Frozen + `--noconsole`: `sys.stdout/stderr` are `None`. The server keeps running (simulated), but errors are invisible. | simulated | Card W1 writes `studio.log`. |
| F18 | `viewer.html` and `index.html` already contain `<meta name="viewport" content="width=device-width, initial-scale=1.0">`. | both files, line 5 | No change needed for viewport. |

---

## 3. Owner decisions (defaults apply if you say nothing)

| ID | Question | Default used by this spec | Why |
|----|----------|---------------------------|-----|
| O1 | Where is `catalog.json`? | **Inside the Tours Directory** (`<TOURS_DIR>/catalog.json`). | It travels with the archive and any cloud backup of that folder. Alternative: next to `config.json`. If you move your Tours Directory, use Export/Import to carry the catalog. |
| O2 | Should the dashboard update the catalog automatically when it loads? | **Yes**, but it only ever writes `catalog.json` (never tour files) and never when the catalog is damaged. | Keeps the catalog current without a button. |
| O3 | May an **offloaded** year be re-downloaded by "Update / Check New Years"? | **No** — shown as "Offloaded (already archived)". | Prevents accidental duplicate archives. |
| O4 | Termux scope in v4.1.0 | **Viewer-only** (play tours, browse, search). Downloading on Termux is not promised (pyexiv2/numpy/Pillow may not install). | Honest scope. |
| O5 | Android family viewer (X3) | **Future / not built in v4.1.0**; X3 is a decision card with options. | Needs real devices. |
| O6 | Does viewing record anything? | **No**. Viewer and viewer files are read-only. Only create/modify operations stamp `tour_info.json`. | Cloud-backup hashes stay stable. |
| O7 | Do we write "last checked" dates for update checks? | **No** (would touch existing year folders). | "Existing year folders untouched." |
| O8 | Keep the old `/api/delete` URL? | **No.** It returns HTTP 410 with a pointer to `/api/tour/remove`. | The old behaviour is unsafe (F1). |

---

## 4. Invariants (every card must keep these — they are also the review checklist)

**Archive safety**
- I1. Nothing in an existing year folder is modified by "Update / Check New Years", by search, by collapsing, by the menu, or by viewing.
- I2. Disk deletion happens only through `tour_removal.two_phase_remove`, only after a server-checked `confirm == "DELETE TOUR"`, only for a **recognized tour folder** (directory, not a symlink, contains `tour_data.json` or `tour_info.json`), only when no job is active.
- I3. "Offload" deletes the folder **only after** `catalog.json` has been written **and read back** containing that tour with `state: offloaded`.
- I4. A damaged `catalog.json` is never overwritten or deleted: it is **moved aside** (`catalog.damaged-<UTC timestamp>.json`) only when the owner clicks "Repair catalog". While damaged, offload is refused.
- I5. Catalog sync never deletes an entry. Only `POST /api/catalog/remove` or `delete` removes entries.
- I6. Import is **merge-only** and **local wins** on conflict; it never deletes a local entry.
- I7. Write order that cannot lose data: Offload = catalog first, folder second. Delete permanently = catalog entry removed first, folder second (if the folder then survives, the next sync re-creates the entry).

**Security**
- S1. Server stays bound to `127.0.0.1`; every endpoint calls `request_allowed()` first.
- S2. Tour names and catalog keys are validated with `safe_tour_path` / `valid_key`: no `..`, no separators, no absolute paths, no symlink escape, not empty, ≤ 255 chars.
- S3. Request bodies are capped (1 MB JSON; 5 MB for catalog import) and must be JSON objects (`request_utils.read_json_body`).
- S4. All server text shown in the UI is inserted with `textContent`.
- S5. No ZIP import/export, no second folder picker, no new viewer framework (Pannellum stays), no network access from the browser.

**Compatibility**
- C1. `tour_data.json` is not changed in shape or units (heading radians, `links[].direction` degrees). v1–v4 tours must open unchanged.
- C2. Only **additive, optional** fields are added to `tour_info.json`, `/api/tours` and `catalog.json`. `schema_version` stays `1`.
- C3. Old `studio.js` must still work against the new `/api/tours` (additive fields only).

---

## 5. Data contracts

### 5.1 `tour_info.json` additions (write-time only)

Added **only** when a tour is created or modified (download, resume, extend, prepend, trim, view-copy changes). Never on view/list.

```json
{
  "schema_version": 1,
  "created_with_version": "4.1.0",
  "last_modified_with_version": "4.1.0",
  "streetlevel_version": "0.13.0",
  "via": [{"lat": 23.1, "lon": 90.2, "link": "https://www.google.com/maps/@23.1,90.2,..."}]
}
```
- `stamp_info(info, modifying=True, creating=False)` (reference: `version_info.py`) sets `schema_version` only if missing/not an int; sets `created_with_version` **only for a newly created tour** (`creating=True`) and never overwrites it; sets `last_modified_with_version` when modifying. A tour made by an older version never receives a made-up `created_with_version`.
- `streetlevel_version` comes from `importlib.metadata`, falling back to the pinned `"0.13.0"` (card G1).
- `via` is new (card Y1), optional, ≤ 20 items.

### 5.2 `catalog.json` (`<TOURS_DIR>/catalog.json`, UTF-8, sorted keys, written atomically)

```json
{
  "catalog_version": 1,
  "app": "streetview-studio",
  "updated_at": "2026-12-02T08:00:00Z",
  "entries": [
    {
      "key": "Village_Road__2022",
      "place_name": "Village Road", "capture_year": 2022, "kind": "year",
      "note": "school to bridge", "image_count": 420, "size_bytes": 9876543210,
      "start": {"lat": 23.1, "lon": 90.2}, "end": {"lat": 23.2, "lon": 90.3},
      "links": {"start": "…", "via": ["…"], "end": "…"},
      "route_sample": [{"lat": 23.1, "lon": 90.2}],
      "scan_id": "…", "positions_total": 430, "positions_covered": 420, "state": "complete",
      "quality": {"zoom": 5, "jpeg_quality": 95},
      "created_with_version": "4.1.0",
      "first_cataloged_at": "…", "last_seen_on_disk_at": "…",
      "offloaded_at": null, "restored_at": null,
      "backup_note": "Google Drive/Archive/2026", "fingerprint": "sha256-hex"
    }
  ]
}
```
- `entries` is a **list**. Identity = `catalog_key(entry.key)` (Unicode NFC + `os.path.normcase`), so Windows case-insensitivity cannot create duplicates. `entry.key` keeps the real folder name.
- `kind` is `"year"` for historical-year tours (`Name__Year`) and `"current"` for legacy/current tours. `state` is the **download** state copied from `tour_info.json` (`complete`/`incomplete`/`downloading`/`cancelled`) and is `null` for legacy tours.
- **On-disk vs offloaded is never stored.** It is **derived at read time**: folder exists in TOURS_DIR → on disk; entry present but folder missing → offloaded (`catalog_core.split_library`). A crash can therefore never leave a wrong state. `offloaded_at` is only an audit note: when the owner chose "Offload".
- `route_sample` ≤ 24 points. `links.via` ≤ 50 strings. `backup_note` is free text (≤ 1000 chars) typed by the owner; the app never opens it as a path.
- Every field is whitelisted and range-checked by `catalog_core.clean_entry`; unknown fields in an imported file are dropped.
- Reference implementation: `catalog_core.py` (load/save/clean/upsert/mark_offloaded/remove/rename/split_library/merge_import/parse_import_bytes), 12 tests in `test_v41_core.py`.

### 5.3 HTTP API (all POST bodies are JSON objects; all go through `request_allowed`)

| Method + path | New/changed | Request | Success | Errors |
|---|---|---|---|---|
| `GET /api/ping` | new (G2) | – | `{"app":"streetview-studio","version":"4.1.0"}` | 403 bad host |
| `GET /api/tours` | additive (A2) | – | existing `{"tours":[…]}` plus per tour `place_key`, `note`, `offloaded:false`; plus top-level `catalog:{state:"ok"\|"missing"\|"damaged", count, dirty}` and `offloaded:[entry,…]` | – |
| `POST /api/catalog/sync` | new (A2) | `{}` | `{"ok":true,"changed":n,"count":m}` | 409 job active or catalog damaged |
| `POST /api/catalog/repair` | new (A1) | `{"action":"move_aside"}` | `{"ok":true,"moved_to":"catalog.damaged-<UTC>.json"}` (a fresh catalog is rebuilt by the next sync) | 409 `not_damaged`, 409 job active |
| `GET /api/catalog/export` | new (A3) | – | the catalog as a download (`Content-Disposition: attachment; filename="streetview-catalog-YYYYMMDD.json"`) | 409 damaged |
| `POST /api/catalog/import` | new (A3) | `{"document":{…catalog json…}}` (body ≤ 5 MB + 4 KB; validated with `clean_document`) | `{"ok":true,"added":n,"kept_local":m,"skipped":k}` | 400 invalid, 413 too large, 409 damaged/job |
| `POST /api/tour/remove` | new (A4) | `{"name":"…","action":"offload"\|"delete","confirm":"DELETE TOUR","backup_note":"…"}` | `{"ok":true,"action":…,"stage":"done"\|"partial","leftover":null\|".deleting-…"}` | 400 bad name / `confirm_required`, 404 `not_on_disk`, 409 job active / damaged catalog / not a recognized tour |
| `POST /api/catalog/remove` | new (A4) | `{"key":"…","confirm":"DELETE TOUR"}` | `{"ok":true}` | 400, 404 `not_in_catalog`, 409 `on_disk` |
| `POST /api/delete` | retired (A4) | any | – | **410** `{"ok":false,"error":"Use /api/tour/remove."}` |
| `GET /api/place-route?name=<tour folder or catalog key>` | new (Y1) | – | `{"ok":true,"place_name","note","start":{lat,lon,link},"via":[{lat,lon,link}],"end":{…},"source":"saved_via"\|"sampled_route"\|"endpoints_only","years_on_disk":[…],"years_offloaded":[…]}` | 404 |
| `POST /api/history/scan` | additive (Y2) | existing + optional `reference_place_key` | `{"ok":true}`; result later has `reference:{place_key,similarity}` | existing |
| `POST /api/history/download` | additive (Y4) | existing + optional `mode:"add_new_years"` and `via_links[]` | `{"ok":true}` | 409 `year_exists` / `year_offloaded`, 400 if `conflict_mode` is sent in this mode |
| `GET /api/config` | additive (W2, X1) | – | existing `{"ok":true,"config":{…}}` plus a sibling `"capabilities":{"folder_picker":bool,"read_only":bool}` | – |

Every new error body is `{"ok":false,"error":"human text","code":"snake_case"}`.

---

## 6. Build order

```
G0 → G1 → G2 → G3          (groundwork; no visible features)
 └→ A1 → A2 → A3 → A4 → A5  (catalog + safe removal; server side)
     └→ U1 → U2 → U3 → U4 → U5 → U6   (dashboard UI)
         └→ Y1 → Y2 → Y3 → Y4          (update / check new years)
W1 → W2 (Windows window)   W3 (mobile CSS; can run any time after U1)
X1 → X2 → X3 (optional)    Z1 (docs, last)
```

| Card | Title | Needs | Size |
|---|---|---|---|
| G0 | Make tests test the real code | – | S |
| G1 | Version stamping at write time | G0 | S |
| G2 | Safe request bodies + `/api/ping` | G0 | S |
| G3 | Lazy imports (no tkinter / no heavy packages needed to start) | G0 | S |
| A1 | Catalog file core | G0 | M |
| A2 | Catalog sync and listing | A1, G2 | M |
| A3 | Catalog export / import | A1, G2 | S |
| A4 | Safe removal endpoints, retire `/api/delete` | A1, A2, G2 | L |
| A5 | Catalog upkeep after rename / trim / extend / download | A2 | M |
| U1 | `⋯` actions menu | A2 | M |
| U2 | Collapsible sections | U1 | S |
| U3 | Instant search | A2, U1 | M |
| U4 | Offloaded cards and library | A2, U1 | M |
| U5 | Typed-confirm delete modal (state-aware) | A4, U1, U4 | M |
| U6 | Catalog tools panel (sync / export / import / repair) | A3, U4 | S |
| Y1 | Persist `via`; `GET /api/place-route` | A2, G1 | M |
| Y2 | "Update / Check New Years" scan | Y1, U1 | M |
| Y3 | New-years picker and download | Y2 | M |
| Y4 | Server-side safety for update mode | Y3 | S |
| W1 | Run modes, control window, single instance, log file | G2, G3 | L |
| W2 | Folder picker through the control window | W1 | S |
| W3 | Mobile responsiveness (dashboard + viewer) | U1 | M |
| X1 | `--viewer-only` read-only mode | G3 | S |
| X2 | Termux quick start | X1, G3 | S |
| X3 | Android family viewer (decision card) | X1 | – |
| Z1 | Docs and final verification | all | S |

Reference files for each card live in `docs/reference_v4_1/` (see its `README.md`). Run the Python reference tests (38) with: `cd docs/reference_v4_1 && PYTHONDONTWRITEBYTECODE=1 python -W ignore -m unittest test_v41_core` and the JS search test with `node test_search_core.js`.


---

## 7. Cards — Group G: Groundwork

### G0 — Make the tests test the real code
**Files:** new `tests/` (repo root); moved `docs/reference_code/test_*.py` except `test_trace_inventory.py`; new `tests/test_live_modules.py`.
**Problem (F9):** run from `docs/reference_code`, the tests import the *docs copies* of `helpers.py`, `jobs.py`, `download_one.py`, so a bug in the live files is never seen. `test_trace_inventory.py` needs `trace_report`, which only exists in `docs/reference_code`.
**Do:**
1. Create `tests/__init__.py` (empty). `git mv docs/reference_code/test_{helpers,history_download,history_tours,jobs_download,match_core,server_depth,verify_tour}.py tests/`.
2. Leave `test_trace_inventory.py` and `trace_report.py` where they are (a docs-only tool). Add one line to `docs/reference_code/README` (or create it) saying so.
3. Add `tests/test_live_modules.py`:
   ```python
   import os, unittest
   import helpers, jobs
   ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   class LiveModules(unittest.TestCase):
       def test_modules_come_from_repo_root(self):
           for module in (helpers, jobs):
               self.assertEqual(os.path.dirname(os.path.abspath(module.__file__)), ROOT, module.__file__)
   ```
4. Run from the repo root: `python -m unittest discover -s tests -t .` (the `-t .` puts the repo root first on `sys.path`).
**Don't:** edit test logic; add pytest or any new dependency; touch `docs/reference_code/*.py` copies other than moving the tests.
**Done-when:** `python -m unittest discover -s tests -t .` from the repo root runs **62** tests (61 moved + 1 guard) and all pass; `python -c "import helpers; print(helpers.__file__)"` from the repo root prints a path inside the repo root; `git status` shows only the moved test files, `tests/__init__.py`, `tests/test_live_modules.py` and the one-line README note.
*Note:* on a machine without tkinter (Termux/Linux) tests that import `server` need card G3 first. On the owner's Windows PC they pass already.

### G1 — Version stamping at write time
**Files:** new `version_info.py` (copy `docs/reference_v4_1/version_info.py`), `server.py`, `build_exe.bat`.
**Problem (F6):** `"streetlevel_version": "0.13.0"` is hard-coded and nothing records which app version created a tour.
**Do:**
1. Copy `version_info.py` to the repo root. It exports `APP_VERSION = "4.1.0"`, `TOUR_INFO_SCHEMA_VERSION = 1`, `streetlevel_version()` and `stamp_info(info, modifying=True)`.
2. In `build_history_tour_info` (server.py ~793) replace the hard-coded `"streetlevel_version": "0.13.0"` with `version_info.streetlevel_version()` and pass the finished dict through `version_info.stamp_info(info, modifying=False, creating=True)`. Only a **newly created** tour gets `created_with_version`.
3. At every place that **rewrites an existing `tour_info.json`** (history workers ~1047, 1060, 1199, 1219; trim ~1675/1685/1708) call `version_info.stamp_info(info)` immediately before `write_json_atomic`. This sets `schema_version` (if missing) and `last_modified_with_version`. It **never** adds `created_with_version` to an older tour (we do not know which version made it) and never replaces an existing one.
4. For a **legacy tour with no `tour_info.json`** that the app modifies (extend, prepend, make view copies, delete view copies, trim), add one helper in `server.py`:
   ```python
   def stamp_tour_folder(tour_path):
       """Best-effort: record the app version after a successful modification. Never fails the operation."""
       try:
           info = load_tour_info(tour_path)               # {} when the file does not exist
           write_json_atomic(os.path.join(tour_path, "tour_info.json"), version_info.stamp_info(info))
       except (OSError, ValueError) as error:
           print(f"Could not stamp {tour_path}: {error}")
   ```
   and call it **after** the main change has succeeded. For a legacy tour the file becomes exactly `{"schema_version": 1, "last_modified_with_version": "4.1.0"}` — no `capture_year`, no `state`, so the tour is still classified as a legacy (non-year) tour, still offers `Extend (+)`, shows no "Incomplete" badge and still verifies healthy (checked in the code: `is_year_tour` looks only at `capture_year`; `verify` only reads `capture_year`, `state`, `plan`).
5. In `server.py` startup print/log use `APP_VERSION` instead of the literal "v3.0.0".
6. `build_exe.bat`: add `--copy-metadata streetlevel` to the PyInstaller line so `importlib.metadata` works inside the frozen exe. (Not verifiable on Linux, see §16.)
**Don't:** write any stamp on a GET, on listing, on verify (read-only), or when the viewer loads; bump `schema_version`; change `tour_data.json`.
**Done-when:** (a) new test `tests/test_version_info.py` (adapt class `Versions` from `docs/reference_v4_1/test_v41_core.py`, 7 tests) passes; (b) a test creates a year tour with a mocked network and the resulting `tour_info.json` has `schema_version==1`, `created_with_version=="4.1.0"`, no `last_modified_with_version`; (c) after Trim, the file has `last_modified_with_version`, and `created_with_version` is **unchanged** (and still absent if it was absent); (d) extending a legacy tour creates the two-field `tour_info.json` above and `/api/tours` still lists it with no `capture_year`/`state` keys, `Verify` still reports healthy; (e) `GET /api/tours`, `/api/verify` and opening `viewer.html` leave every file's `st_mtime_ns` unchanged; (f) owner check on Windows: the built exe starts and a new tour's `tour_info.json` shows `"streetlevel_version": "0.13.0"`.

### G2 — Safe request bodies + `/api/ping`
**Files:** new `request_utils.py`, `instance_probe.py` (copy from reference), `server.py`.
**Problem (F2):** a malformed request kills the connection with no answer; a non-string field raises.
**Do:**
1. Copy `request_utils.py` (`read_json_body(headers, rfile, max_bytes=1 MB) -> (payload, None) | (None, (message, code))` and `text_field(payload, key, max_len=500, required=True)`) and `instance_probe.py` (`ping_payload(version)`, `find_running_instance`).
2. In `do_POST`, replace the two lines `length = int(...)` and `payload = json.loads(...)` with: parse the path first; for `/api/upload-audio` keep the existing path; for all other paths call `read_json_body`; on error `return self.send_json({"ok": False, "error": message, "code": "bad_request"}, code)`.
3. Keep the `Content-Type: application/json` check (415) **before** reading the body.
4. Replace `payload.get("name")`-style reads in `/api/rename`, `/api/open-folder` and the new endpoints with `text_field(...)`; a non-string value must produce HTTP 400, never an exception.
5. Add `GET /api/ping` returning `ping_payload(APP_VERSION)`. It must go through `request_allowed()` like every other route.
**Don't:** relax `request_allowed`; accept form-encoded or non-object JSON; raise the 1 MB cap (catalog import uses its own cap, card A3).
**Done-when:** tests: invalid JSON → 400; JSON array/number/string → 400; `Content-Length: abc` → 400; 2 MB body → 413; empty body on a no-argument endpoint → `{}` accepted; `{"old_name": 5}` to `/api/rename` → 400; after each bad request a following good request on a **new** connection still works; `/api/ping` returns the app signature and returns 403 for a bad `Host`.

### G3 — Lazy imports (start without tkinter and without the heavy packages)
**Files:** `server.py`, `helpers.py`. Reference: `docs/reference_v4_1/lazy_imports.patch` (applies cleanly to `v4-dev@df79814` with `git apply`; tested).
**Problem (F3, F4, F5):** `python server.py` fails on Termux because of `import tkinter`; a viewer-only install cannot start without PIL/numpy/requests/streetlevel/pyexiv2.
**Do:**
1. Apply the patch (`git apply docs/reference_v4_1/lazy_imports.patch`) or make the same edits by hand:
   - `server.py`: delete the two top-level tkinter imports; import `tkinter` / `filedialog` **inside** the `/api/browse-folder` `try:` block (the existing `except Exception` already returns "Folder picker unavailable").
   - `server.py`: move `PIL`, `streetlevel`, `download_one`, `view_copy` into one `try/except ImportError` that sets the names to `None` and stores `DOWNLOADER_IMPORT_ERROR`.
   - `server.py`: add `NEEDS_DOWNLOADER` (paths: scan, download, extend, prepend, history/scan, history/download, history/resume, verify, view-copies, delete-view-copies) and, in `do_POST`, answer those with **HTTP 501** JSON `{"ok": false, "error": "This install is viewer-only (missing: …)."}` when `DOWNLOADER_IMPORT_ERROR` is set (read the request body first so the connection stays clean).
   - `server.py`: in `tour_view_copy_flags`, `continue` when `Image is None` (otherwise **every tour vanishes** from `/api/tours`, because of F5).
   - `helpers.py`: import `requests` in a `try/except ImportError`; `TimeoutSession` subclasses `requests.Session` or `object` and raises `RuntimeError` in `__init__` if `requests` is missing; import `numpy` inside `save_depth`.
2. Do **not** change `jobs.py`, `inventory.py`, `match_core.py` (already standard-library only).
**Don't:** hide the missing-package reason; add a new `except Exception`; change any endpoint's behaviour when the packages **are** installed.
**Done-when:** (a) with `sys.modules[name] = None` for `tkinter, _tkinter, PIL, numpy, requests, streetlevel, pyexiv2`, `import server` succeeds and `server.DOWNLOADER_IMPORT_ERROR` is a string; (b) a server started that way answers `/api/tours` (3 synthetic tours listed), `/viewer.html` (200), `/tours/<name>/tour_data.json` (200), `/api/rename` (200), returns **501** for `/api/scan` and `/api/verify`, and **500 "Folder picker unavailable"** for `/api/browse-folder` without crashing; (c) the 62 tests from G0 pass **without** a tkinter stub; (d) with all packages installed `DOWNLOADER_IMPORT_ERROR is None`. *(All four were run for this spec on a patched copy; the repo's own 61 live tests passed there.)*

---

## 8. Cards — Group A: Archive catalog and safe removal (server side)

General rules for A-cards: catalog code lives in `catalog_core.py` (pure functions, no HTTP). The HTTP glue in `server.py` is thin. Lock order is always **`jobs.JOB_LOCK` first, then `catalog_core.CATALOG_LOCK`** — never the reverse. Anything that changes the catalog or deletes a folder refuses with 409 while a job is active.

### A1 — Catalog file core
**Files:** new `catalog_core.py` (copy), `server.py` (tiny glue), `.gitignore`.
**Do:**
1. Copy `catalog_core.py` unchanged. Add `catalog.json`, `catalog.json.bak`, `catalog.json.part` and `catalog.damaged-*.json` to `.gitignore` (they live in the Tours Directory, which is normally already ignored; add anyway).
2. Add a helper `server.catalog_status()` → `(catalog, status)` using `catalog_core.load_catalog(TOURS_DIR)`; `status` is `"ok"`, `"missing"` or `"damaged"`.
3. Add `POST /api/catalog/repair` `{"action":"move_aside"}`: only when status is `damaged`; calls `move_damaged_aside` (renames to `catalog.damaged-<UTC>.json`, never deletes); 409 `not_damaged` otherwise or while a job runs.
4. `/api/tours` listing must skip `catalog.json*` files (they are files, not directories, so the existing `os.path.isdir` check already skips them — add a test that proves it).
**Don't:** write the catalog from a GET handler other than via A2's rule; overwrite a damaged file; read the catalog on the hot path of every request.
**Done-when:** the 12 `Catalog` reference tests (class `Catalog` in `test_v41_core.py`) pass in the repo; a hand-corrupted `catalog.json` (e.g. `{`) is reported `damaged`, is untouched by listing, and `repair` moves it to `catalog.damaged-*.json`; `.bak` exists only after a second successful save and only from a readable file.

### A2 — Catalog sync and listing
**Files:** `server.py`.
**Problem (F5, F15):** `/api/tours` has no `note` or `place_key`, and nothing records tours in the catalog.
**Do:**
1. In `/api/tours`, for each tour add (additively, after the existing fields): `place_key` (`place_update.place_key(name, info)` — copy `place_update.py` now), `note` (string from `tour_info.note`, ≤ 500 chars, else `""`), `offloaded: false`.
2. Reuse the data the listing already computes (`size_bytes`, `data`, `tour_info`) to build catalog entries with `catalog_core.entry_from_tour(...)`. **Do not** add another `os.walk` or image open per tour.
3. Add top-level `catalog: {"state": status, "count": n, "dirty": bool}` and `offloaded: [entry, …]` (= `split_library(catalog, on_disk_names)`), where every offloaded entry also carries a server-computed `place_key` (`place_key(entry.key, {"place_name": entry.place_name})`) so the browser never has to compute one. `dirty` is true when an on-disk tour is missing from the catalog or an entry would change (use `upsert_seen_on_disk` on a deep copy).
4. `POST /api/catalog/sync`: under `JOB_LOCK` then `CATALOG_LOCK`, if status is `ok` or `missing`, upsert every recognized on-disk tour (a legacy tour records `created_with_version: null`), `save_catalog`, return `{"ok":true,"changed":n,"count":m}`. If `damaged` → 409 `catalog_damaged`, nothing written.
5. The dashboard calls `/api/catalog/sync` **once after load only when `catalog.dirty` is true and `catalog.state != "damaged"`** (decision O2). The viewer never calls it.
6. Wrap the new per-tour code so an exception in catalog logic can never hide a tour: build the catalog entry in its own `try/except (OSError, ValueError, TypeError, KeyError)`; on failure skip only the entry.
**Don't:** write `tour_info.json` or any file inside a tour folder; remove entries; change the existing field names or types.
**Done-when:** tests: first sync creates entries for 3 synthetic tours (including one legacy tour with no `tour_info.json`); second sync reports `changed: 0` and does not rewrite the file (compare `os.stat().st_mtime_ns`); deleting a tour folder by hand makes its entry appear in `offloaded[]` with **no** write to the catalog; re-adding the folder clears `offloaded_at` and sets `restored_at`; `backup_note` typed earlier survives a re-sync; a catalog in `damaged` state → sync 409 and the file bytes are unchanged; old-format clients still work (existing dashboard test or manual: the dashboard loads and lists tours).

### A3 — Catalog export / import
**Files:** `server.py`.
**Do:**
1. `GET /api/catalog/export`: `Content-Type: application/json; charset=utf-8`, `Content-Disposition: attachment; filename="streetview-catalog-YYYYMMDD.json"`, body = `json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True)`. 409 `catalog_damaged` if damaged; for a `missing` catalog export an empty one.
2. `POST /api/catalog/import` `{"document": {...}}`: read body with `read_json_body(..., max_bytes=catalog_core.MAX_IMPORT_BYTES + 4096)`; `catalog_core.clean_document(document)` (ValueError → 400 with the message); then `merge_import(local, imported)` and `save_catalog`. **Local entries win; nothing local is deleted.** Reject more than `MAX_ENTRIES` (5000) entries. Return `{"ok":true,"added":n,"kept_local":m,"skipped":k}`.
3. `POST /api/catalog/note` `{"key","backup_note"}` (≤ 1000 chars, `text_field`): sets `backup_note` on an existing entry (404 `not_in_catalog` otherwise; 409 job active / damaged). It is the only way to edit the note after offloading.
4. Import and note-editing are refused (409) while a job runs or the local catalog is damaged.
**Don't:** accept ZIPs; accept a file path; execute or follow any value from the file (`backup_note` is display text only); keep unknown fields.
**Done-when:** round trip export → import into an empty Tours Directory restores all entries; importing the same file twice reports `added: 0`; a file with `"key": "../x"`, an absolute path or a 300-char key is skipped; a 6 MB body → 413; an entry that exists locally with a different `backup_note` keeps the local note; 5001 entries → 400.

### A4 — Safe removal endpoints, retire `/api/delete`
**Files:** new `tour_removal.py` (copy), `server.py`, `.gitignore`-free.
**Problem (F1):** one request deletes any folder with no confirmation.
**Do:**
1. Copy `tour_removal.py` (`CONFIRM_PHRASE`, `confirm_ok`, `is_recognized_tour_folder`, `two_phase_remove`, `sweep_deleting`).
2. `POST /api/tour/remove` `{"name","action","confirm","backup_note"?}` — order of checks, each failure returns its own status and changes nothing: JSON object → `action` in `offload|delete` → `confirm_ok(confirm)` else 400 `confirm_required` → `safe_tour_path(name)` else 400 → folder exists else 404 `not_on_disk` → `is_recognized_tour_folder` else 409 `not_a_tour` → job not active else 409 → catalog status not `damaged` else 409 `catalog_damaged`.
3. **offload:** under both locks: build/refresh the entry (`entry_from_tour`) → `mark_offloaded(entry, backup_note)` → `save_catalog` → **re-read with `load_catalog` and confirm the entry exists with `offloaded_at` set** (else 500, nothing deleted) → `two_phase_remove`. If its stage is `"rename"` (nothing deleted) → clear `offloaded_at`, save, return 500 with the OS error. If `"partial"` → return ok with `stage:"partial"` and `leftover`.
4. **delete:** under both locks: `remove_entry` + `save_catalog` first, then `two_phase_remove`. If the rename step fails, return 500; the folder survives and the next sync re-creates the entry.
5. `POST /api/catalog/remove` `{"key","confirm"}`: `confirm_ok` → `valid_key` → entry exists else 404 `not_in_catalog` → folder **must not exist** else 409 `on_disk` → job not active → `remove_entry` + save.
6. `POST /api/delete` → **410** `{"ok":false,"error":"Use /api/tour/remove.","code":"gone"}` (decision O8). Remove nothing else.
7. At server start (after TOURS_DIR is resolved, before serving) call `sweep_deleting(TOURS_DIR)`; log leftovers. `/api/tours` must never list names that start with `.deleting-` (hidden folders are already skipped by the "has tour_data/tour_info" test; add a test).
8. **Interim UI so the app stays usable until card U5:** change `deleteTour(name)` in `studio.js` (~line 1364) to ask with `prompt('Type DELETE TOUR to permanently delete "<name>" from disk and catalog:')`, abort unless the answer is non-empty, then `POST /api/tour/remove` `{name, action:"delete", confirm: <what was typed>}` and show `data.error` with the existing `alert` on failure. Card U5 replaces this with the proper modal.
**Don't:** accept `confirm` in any other case/spacing than `DELETE TOUR` (only leading/trailing whitespace is forgiven); follow symlinks (`is_recognized_tour_folder` rejects them); delete anything that is not a direct child of TOURS_DIR; call `shutil.rmtree` anywhere except through `tour_removal`.
**Done-when:** tests (use temp dirs): wrong/missing/lower-case confirm → 400 and folder intact; non-tour folder (no `tour_data.json`/`tour_info.json`) → 409 and intact; symlink to another folder → 409 and the target intact; `..`, `a/b`, absolute path, empty name → 400; offload of a tour **when the catalog cannot be saved** (make the folder read-only or monkey-patch `save_catalog` to raise) → folder intact, HTTP 500; offload success → entry has `offloaded_at`, folder gone, `/api/tours` lists it under `offloaded[]`; delete success → entry gone **and** folder gone; delete while a job is active → 409; `catalog/remove` of an on-disk tour → 409; of a missing key → 404; of an offloaded key with correct phrase → 200; `/api/delete` → 410; the interim `deleteTour` prompt deletes with the right phrase and does nothing on cancel; a leftover `.deleting-abc` folder is removed at startup; read-only files inside a tour (Windows attribute / POSIX mode) still delete (the reference handles it, test passes as non-root).

### A5 — Catalog upkeep after other operations
**Files:** `server.py`.
**Do:** after each of these succeed, refresh that tour's catalog entry (`upsert_seen_on_disk`, save only if it changed) and, for rename, call `rename_entry(old, new)` first: rename (`/api/rename`), trim, extend, prepend, history download finish (per year folder), history resume finish, make/delete view copies (sizes change). Use one helper `server.catalog_refresh(name)` that never raises: it logs and returns `False` on failure.
**Don't:** let a catalog failure fail the user's operation (the tour operation already succeeded; the next sync repairs the catalog); hold `CATALOG_LOCK` while doing network or image work.
**Done-when:** rename keeps `backup_note`, `first_cataloged_at` and the key changes; after extend the `image_count` and `size_bytes` in the entry match the folder; with a read-only catalog directory the operation still returns success; no operation touches `tour_info.json` more than before this card.


---

## 9. Cards — Group U: Dashboard UI (`studio/index.html`, `studio/style.css`, `studio/studio.js`)

General rules for U-cards: files copied from `docs/reference_v4_1/` go to `studio/` with the same name; load order in `index.html` is `style.css`, then `v41_ui.css`; scripts `search_core.js`, `ui_state.js`, `actions_menu.js`, `typed_confirm.js` come **before** `studio.js`. No frameworks, no bundler. Server text goes into the page with `textContent` only. `studio.js` is a single large file, so make **small, local edits** inside `renderTours` and the functions named in each card.

Browser checks for U-cards (optional for the AI, easy for the owner): `node docs/reference_v4_1/tools/ui_component_check.js` (36 checks) and `node docs/reference_v4_1/tools/dashboard_layout_check.js`. Both need `npm i puppeteer-core` and Chrome (`CHROME=/path/to/chrome`). They were run for this spec and pass.

### U1 — `⋯` actions menu on every tour card
**Files:** `studio/actions_menu.js`, `studio/v41_ui.css` (copy both), `studio/index.html`, `studio/studio.js` (`renderTours`, ~1042–1210).
**Problem:** 8 buttons per card (F13); on a phone they wrap into a wall of buttons.
**Do:**
1. Copy the two files; add `<link rel="stylesheet" href="v41_ui.css">` after `style.css` and `<script src="actions_menu.js"></script>` before `studio.js`.
2. In `renderTours`, replace the current button list with exactly this DOM order inside `.tour-actions`: **`Resume / Repair`** (only when the tour is incomplete — F14: it must stay visible), then the **`⋯` button** (`<button type="button" class="btn small secondary actions-more" aria-label="More actions for <name>">⋯</button>`, glyph set with `textContent`), then **`Open Viewer`** (primary, last, so it sits on the right: `v41_ui.css` sets `.tour-actions{justify-content:flex-end}`).
3. Build the menu items in one function `buildMenuItems(t, activeJob, moreButton)` returning, in this order: `Verify`; view copies item (label as today: `Make View Copies` / `Delete View Copies` / `8K Ready` disabled with the existing title); `Extend (+)` (non-year tours only); `Trim (−)` (disabled when `t.count <= 1`, title "Tours must keep at least one image"); `Folder`; `Rename`; then (with `separatorBefore`) the **danger** item(s). In U1 the only danger item is `Delete…` which calls the existing `deleteTour(t.name)`; U5 replaces it.
4. Each `onSelect` calls the **existing** handler. Handlers that need a "busy button" get `moreButton` (F13: they only toggle `.disabled` and call `.closest('.tour-item')`).
5. While a job is active, `Verify` and `Resume / Repair` stay disabled exactly as today (`activeJob`).
6. `attachActionsMenu(moreButton, () => buildMenuItems(...))`.
**Don't:** use `innerHTML`; put the popup inside the card (F11); register a document-level listener per card (the reference handles one open menu at a time); rename the labels users know from `USER_GUIDE.md`.
**Done-when:** on desktop and at 360 px: each card shows at most 2–3 buttons; the menu opens below the `⋯` (flips above if there is no room, becomes a bottom sheet at ≤ 640 px); ↑/↓/Home/End move, disabled items are skipped, Esc closes and returns focus to `⋯`, outside click/scroll/resize closes; every menu item still performs its old action; `ui_component_check.js` passes (it covers placement, keyboard, disabled items, labels-as-text).

### U2 — Collapsible sections
**Files:** `studio/ui_state.js` (copy), `studio/index.html` (~133), `studio/studio.js` (`renderTours`), `studio/v41_ui.css`.
**Do:**
1. In `index.html` turn the header `<h2>Saved Road Tours</h2>` into `<h2><button type="button" id="saved-tours-toggle" class="section-toggle">Saved Road Tours</button></h2>` and give the tours list container a stable `id="saved-tours-body"` (wrap `#tours-list` and the future toolbar, not the `Refresh List` button).
2. Once, at page start: `UiState.makeCollapsible('section:saved-tours', toggle, body, false)`.
3. Place groups (rendered only when more than one place exists — keep this rule): replace the `<h3 class="tour-place-heading">` text with a `section-toggle` button containing the place name and the year count; the group's `.tour-place-grid` is the body. Persist as `place:<place_key>` (use the server `place_key`). Default: expanded.
4. `renderTours` re-creates the DOM each time, so call `makeCollapsible` for each group at render time (it reads the saved state) — do **not** keep stale element references.
5. When a search query is active (card U3) pass `forceOpen = true` so matches are never hidden by an old collapsed state; the saved state is untouched.
**Don't:** store anything on the server; store tour names or notes in localStorage (only the id → boolean map under the key `svs.collapsed.v1`); let a localStorage error break rendering (the helper already `try/catch`es).
**Done-when:** collapsing the whole section hides the list and the search box stays reachable only if it is outside the body; reload keeps the state; a corrupt `svs.collapsed.v1` value, or `localStorage.setItem` throwing, does not break the page (both covered in `ui_component_check.js`); `aria-expanded` is correct; the toggle is keyboard-operable (Enter/Space) and ≥ 44 px high on touch.

### U3 — Instant search (local tours and offloaded catalog)
**Files:** `studio/search_core.js` (copy), `studio/index.html`, `studio/studio.js`, `studio/v41_ui.css`.
**Do:**
1. Add above the list (inside the Saved Road Tours card, outside the collapsible body): `<div class="library-toolbar"><input id="library-search" class="library-search" type="search" placeholder="Search place, year or note…" aria-label="Search saved tours" autocomplete="off"><span id="library-count" class="library-count" aria-live="polite"></span></div>`.
2. Keep module state `libraryQuery`. In `renderTours`, build `items = tours (on disk) + data.offloaded` and filter with `SearchCore.filterItems(items, libraryQuery)` using the fields `place_name`, `name` (offloaded: `key`), `capture_year`, `note`, `backup_note`. `loadTours()` (~986) must pass the new `offloaded` array through to `renderTours`.
3. Typing filters instantly: handle the `input` event, but ignore it while `event.isComposing` (Bengali/phonetic keyboards) and re-run on `compositionend`. Do not debounce with timers; one `requestAnimationFrame` coalesce is fine.
4. Show `"<shown> of <total>"` in `#library-count`; when nothing matches show a message with a `Clear search` button; `Esc` in the input clears it.
5. Matching rules are the ones in `search_core.js` (tested): NFKC, case-insensitive, `_` equals a space, **Bengali digits equal ASCII digits**, every typed word must match somewhere (AND), searches place name, folder name, year, route note and (for offloaded) the backup note.
6. The query is **not** stored anywhere. No network request is made per keystroke.
**Don't:** re-create the `<input>` on render (it would lose focus and the IME state): it must live outside the re-rendered container; search `tour_data.json`; send the query to the server.
**Done-when:** `node docs/reference_v4_1/test_search_core.js` passes (it covers: `2022` and `২০২২` match the same tours, `village_road` matches "Village Road", Bengali text, route note, backup note, items without optional fields, NFD/NFC forms of the same Bengali letter); in the browser, typing `2022` leaves only 2022 tours **and** offloaded 2022 entries; clearing restores all; typing keeps focus; a Bengali IME composition does not flicker the list; with groups collapsed a search still shows the matching groups (U2 `forceOpen`).

### U4 — Offloaded tours in the library
**Files:** `studio/studio.js`, `studio/v41_ui.css`.
**Do:**
1. Render each `data.offloaded` entry with the same card layout and place grouping (`entry.place_key`), class `tour-item is-offloaded`, plus the badge `<span class="badge-offloaded">Offloaded / Not on Disk</span>`.
2. Card text: `Place — Year` (or the key for legacy), image count and size from the entry, `Backup: <backup_note>` when present, `Offloaded <date>`, and the first 8 characters of `fingerprint` (labelled "Fingerprint", for comparing with a restored copy).
3. Buttons: `Open Viewer` rendered **disabled** with title "Not on this disk" (the primary button stays in place so the card looks consistent). The `⋯` menu contains the disk actions **disabled** with the same title (`Verify`, `Make View Copies`, `Extend (+)`, `Trim (−)`, `Folder`, `Rename`), then enabled `Edit backup note…` (prompts, then `POST /api/catalog/note`), `Update / Check New Years` (card Y2 — allowed because it only reads the saved route), and, after a separator, the danger item `Remove from Catalog` (U5).
4. Never request `/tours/<offloaded name>/…`, never add it to the verification map, never offer `Resume / Repair`.
5. If the same folder reappears on disk (copied back), the server stops listing it as offloaded on its own (derived state) and the next sync records `restored_at`; the UI needs no special case.
**Don't:** make the whole card clickable; hide offloaded tours when "Saved Road Tours" shows only one place; mix offloaded cards into the on-disk count shown by `Refresh List`.
**Done-when:** with 2 on-disk and 2 offloaded fixtures: the offloaded cards show the badge; `Open Viewer` has the `disabled` attribute; menu items listed above are disabled/enabled as written; the browser network log contains no request for an offloaded folder; search (U3) finds offloaded entries by place, year, note and backup note; the layout passes `dashboard_layout_check.js` at 320/360/390 px.

### U5 — Typed-confirm delete modal (state-aware)
**Files:** `studio/typed_confirm.js` (copy), `studio/studio.js`, `studio/v41_ui.css`.
**Do:**
1. Add `async function requestRemoval(t)` choosing by state. **On disk** → the menu shows **two** separate danger items: `Offload / Remove from Disk (Keep in Catalog)` and `Delete Permanently (Disk + Catalog)`. **Offloaded** → one item: `Remove from Catalog`. Delete the interim `deleteTour` prompt (card A4, step 8).
2. Each item calls `askTypedConfirm({...})` with `phrase: 'DELETE TOUR'`:
   - Offload: title `Offload "<name>" from this computer?`; lines: `This deletes the folder (<count> images, <size> MB) from this disk. A record stays in the catalog.`, `Only continue if you already copied this folder to your cloud or another disk. StreetView Studio cannot bring it back.`; `withNote: 'Where is your backup? (optional)'`; `confirmLabel: 'Offload (remove from disk)'`.
   - Delete permanently: title `Delete "<name>" permanently?`; lines: `The folder and its catalog record will be erased. This cannot be undone.`; `confirmLabel: 'Delete permanently'`.
   - Remove from catalog: title `Remove "<name>" from the catalog?`; line: `Nothing is deleted from disk (this tour is not on this disk). The catalog will forget it.`; `confirmLabel: 'Remove from catalog'`.
3. If `result.confirmed` is false → do nothing (no request). Otherwise send to `/api/tour/remove` (`action: "offload"` or `"delete"`, `confirm: 'DELETE TOUR'`, `backup_note: result.note`) or `/api/catalog/remove`.
4. Result handling with `alert` (the app's existing error style): `ok` → `loadTours()`; `stage: "partial"` → alert that leftovers will be cleaned at the next start; HTTP 409 `catalog_damaged` → alert "The catalog file is damaged; use Repair in the catalog panel first"; HTTP 409 (job running) → the server message.
**Don't:** use `window.confirm/prompt`; pre-fill the phrase; enable the Confirm button for anything but exactly `DELETE TOUR` (leading/trailing spaces are forgiven, case and inner spacing are not); trust the client check (the server verifies again, card A4); append the modal inside a `.card` (F11: it is appended to `body`, which the reference does).
**Done-when:** `ui_component_check.js` passes (it covers: disabled until exact phrase; rejects `delete tour`, `DELETE`, `DELETE TOUR!`, `DELETETOUR`, `DELETE  TOUR`; accepts `  DELETE TOUR `; Enter confirms only when valid; Esc/backdrop cancel; focus trap; text not HTML; modal fills the viewport; input font ≥ 16 px so iOS does not zoom); manual on the owner's PC: choose Offload on a *copy* of a tour, folder disappears, card returns as "Offloaded / Not on Disk" with the note; Delete Permanently removes both; Remove from Catalog on an offloaded card removes only the record; cancelling any of the three changes nothing.

### U6 — Catalog tools panel
**Files:** `studio/index.html`, `studio/studio.js`, `studio/v41_ui.css`.
**Do:** below the library (inside the Saved Road Tours card) add a small panel: a status line from `data.catalog` (`Catalog: N tours, M offloaded`), `Export catalog` (`<a href="/api/catalog/export" download>` styled as a button), `Import catalog…` (hidden `<input type="file" accept=".json,application/json">`: reject files > 5 MB before reading, `FileReader.readAsText`, `JSON.parse` inside `try/catch`, then `POST /api/catalog/import {document}`; show `Added N, kept M local, skipped K` with `textContent`), and — only when `data.catalog.state === "damaged"` — a red banner "catalog.json is damaged. It was left untouched." with a `Repair catalog (move damaged file aside)` button (`POST /api/catalog/repair {action:"move_aside"}` then `POST /api/catalog/sync`). After sync/import/repair call `loadTours()`.
**Don't:** upload anything anywhere but our server; auto-sync when damaged; offer ZIP.
**Done-when:** export then import into a fresh Tours Directory shows the offloaded cards; importing twice shows `Added 0`; a damaged catalog shows the banner and no offload/delete item works until repaired.

---

## 10. Cards — Group Y: Update / Check New Years

Design in one paragraph: the saved start / via / end links and the place name already exist in `tour_info.json` (or in the catalog for offloaded years). Y1 makes them complete (store `via`). Y2 **pre-fills the existing manual "historical route" form** from those saved values and presses its existing Scan button, so everything after the scan (year cards, progress, download, results) is the code that already works. Y3/Y4 make that flow **add-only**: years that already exist cannot be selected, and the server refuses to touch an existing folder.

### Y1 — Persist `via`; `GET /api/place-route`
**Files:** `server.py`, `place_update.py` (already copied in A2), `studio/studio.js`.
**Problem (F6, F8):** `via_links` are used for the scan but never saved, and the download request does not carry them.
**Do:**
1. `/api/history/download` accepts optional `via_links` (list of ≤ 20 strings, each ≤ 2000 chars). Parse each with `parse_point_link(link, f"Via point {n}")`; any error → 400. Pass the parsed list to `history_download_worker` → `build_history_tour_info(..., via=[{"lat","lon","link"}, …])`, stored as `info["via"]`. Add the new argument with a default (`via=None` → key omitted) so old callers and tests are unaffected.
2. `studio.js` `requestHistoryDownload` (~234): add `via_links: getHistoryRouteLinks().viaLinks` to the payload (look at the return value of `getHistoryRouteLinks`, ~292, for the property name).
3. `GET /api/place-route?name=<tour folder or catalog key>`:
   - Resolve the named tour: on disk (`safe_tour_path` + `load_tour_info`) or catalog entry (`valid_key`). Unknown → 404.
   - Candidates = all on-disk tours and catalog entries with the same `place_key`. Prefer a candidate that has saved `via` (or catalog `links.via`); otherwise the one with the longest `route`/`route_sample`.
   - Build `start`/`end` as `{lat, lon, link}`; if a saved link is missing use `place_update.synthesize_link(lat, lon)`.
   - `via`: saved `via` → `source:"saved_via"`; else if the route has ≥ 3 points → sample up to **8** points **evenly by index, excluding the first and last**, keep order, links from `synthesize_link` → `source:"sampled_route"`; else `[]` → `source:"endpoints_only"`.
   - Include `place_name` (exactly as saved), `note`, `years_on_disk`, `years_offloaded` (`place_update.existing_years`).
4. Never return filesystem paths. Return at most the data listed.
**Don't:** accept coordinates from the client for this endpoint; read more than the `tour_info.json` files of tours with the same `place_key`; change `route[]` or any existing file.
**Done-when:** tests: saved `via` round-trips (download with two via links → `tour_info.json` has two `via` objects with `lat/lon/link`); a tour with only `start/end/route` returns `sampled_route` with ≤ 8 points, all of them on the saved route, in order; a legacy tour with no `tour_info.json` and a `tour_data.json` route also works (sampled from the data points); a place whose every year is offloaded works from the catalog; unknown name → 404; `Village Road` 2022 and 2024 resolve to one `place_key`; a bool/str `via_links` element → 400.

### Y2 — "Update / Check New Years" scan
**Files:** `studio/studio.js`, `server.py` (small, additive).
**Do:**
1. Entry points (year tours only, on disk or offloaded): the menu item `Update / Check New Years` in `⋯`, and — when place groups are shown — a small button of the same name in the group header (U2).
2. On click call `GET /api/place-route?name=<tour>`. Show a small modal: place name; `Start` / `Via (n)` / `End` summary lines (coordinates, not raw links); the **source note** — `Using the route points saved with your tour.` (saved_via), `Using points sampled from your saved route.` (sampled_route) or, in warning colour, `Only start and end were saved; the route between them may differ from your original.` (endpoints_only); the years already saved (✓ on disk, ☁ offloaded); buttons `Scan route` / `Cancel`.
3. `Scan route`: set `#tour-name`, `#start-link`, `#end-link`, `#route-note` and the via rows (`addViaPointRow(link)`, after clearing existing rows) from the response, set `updateContext = {place_key, place_name, years_on_disk, years_offloaded}` and call the existing scan button handler (`btnScan.click()`, studio.js ~123). Scroll the scan results into view.
4. `server.py` `/api/history/scan`: accept optional `reference_place_key` (string ≤ 200). After the worker builds the result, if a reference route is available (best candidate of Y1) compute `route_similarity(reference_route, scanned_route)` and store `result["reference"] = {"place_key": …, "similarity": {…}}`. If no reference route exists, omit the key. Failures here must not fail the scan.
5. If a job is already running the existing 409 message appears; nothing is queued.
**Don't:** ask the person to paste links; change the manual form's behaviour when `updateContext` is `null`; write any file; mark a tour as "checked".
**Done-when:** with a saved year tour, pressing `Update / Check New Years` and `Scan route` starts a scan with **no typing**, and the request body equals the saved start/via/end/name/note (inspect in dev tools); a legacy tour sends ≤ 8 sampled via links and the modal shows the "sampled" note; a tour whose years are all offloaded works the same; before and after the action every file under the tour folders has the same `st_mtime_ns` (no write).

### Y3 — New-years picker and download
**Files:** `studio/studio.js` (`createYearCard` ~683, `renderHistoryScan` ~426, `requestHistoryDownload` ~234).
**Do:**
1. When `updateContext` is set, `createYearCard(year, result)` marks a year that exists locally or in the catalog: `Saved on disk ✓` (or `Saved — incomplete, use Resume / Repair` when its state is not `complete`) or `Offloaded ☁ already archived` (O3) — **no checkbox/selection control**, greyed. New years look and behave as today (unchecked by default).
2. If the scan finds no new year: show `No new capture years since your last archive.` and a `Done` button that clears `updateContext`.
3. If `result.reference.similarity.status === "changed"` show a warning above the list: `The new scan follows a different road than your saved route (X % of your saved points are within 12 m). New years may not line up with your old ones.` and require ticking `I understand, continue` before the download button is enabled. `same` shows nothing.
4. `requestHistoryDownload`: when `updateContext` is set, send `mode: "add_new_years"` and `name: updateContext.place_name` (the saved name, never a retyped one), **and never send `conflict_mode`**. If the server still answers 409 `year_exists` / `year_offloaded`, show an `alert` with the folder names and stop. In update mode the existing `prompt("… Type resume, redo or new …")` branch must be unreachable (guard it with `if (updateContext) …return`).
5. After a finished download call `loadTours()` and clear `updateContext`. New years appear in the same place group (same `place_key`).
**Don't:** offer redo/backup/new-name for existing years in update mode; select years automatically; change the manual flow when `updateContext` is `null`.
**Done-when:** manual with two real or synthetic years: saved years are greyed and cannot be selected; only new years can be ticked; the request payload has `mode: "add_new_years"`, the saved place name, no `conflict_mode`; after the download the new year folder sits next to the old ones and the old folders are byte-identical (compare file hashes before/after — they must match).

### Y4 — Server-side safety for update mode
**Files:** `server.py` (`/api/history/download`, `/api/history/scan`).
**Do:** when `payload.get("mode") == "add_new_years"`:
1. `conflict_mode` present (even empty string is allowed as "absent"; any other value) → 400 `bad_mode`.
2. For every selected year, if its folder `os.path.lexists` → 409 `year_exists` with `details` (reuse the existing details builder); if the catalog (state `ok`) has an entry with the same `place_key` and `capture_year` and the folder is absent → 409 `year_offloaded`. Check **all** years before starting; nothing is created if any fails.
3. `scan_result.reference.place_key` must equal `place_key(name, {})` of the requested `name`, else 400 `place_mismatch` (the scan was made for a different place).
4. Do not reach `backup_history_folder` or any resume/redo branch in this mode.
5. Unknown `mode` values → 400.
**Don't:** weaken the existing no-mode behaviour (still 409 + conflict choices for the manual flow).
**Done-when:** tests: existing year + `add_new_years` → 409 `year_exists` and the folder bytes are unchanged; `conflict_mode:"redo_backup"` in this mode → 400 and nothing changes; an offloaded year → 409 `year_offloaded`; a scan made for place A used with name B → 400; two selected years where one exists → 409 and the other is **not** created; a normal new year downloads (mocked network) into `Name__Year` and gets `via`, `created_with_version`.


---

## 11. Cards — Group W: Windows control window and mobile

### W1 — Run modes, native control window, single instance, log file
**Files:** `server.py` (the `if __name__ == "__main__":` block, ~2640), new `control_core.py`, `control_window.py`, `ui_bridge.py`, `instance_probe.py` (G2 already copied the last one), `build_exe.bat`.
**Problem (F10, F17):** a double-clicked exe shows a black console; closing it kills the server with no warning; a second launch starts a second server (the port scan in `create_http_server` just takes 8081) on the **same** Tours Directory; with `--noconsole` errors are invisible.
**Do:**
1. Copy the four modules. `control_core.py` is pure logic (3 tests); `control_window.py` is the only file that imports tkinter, and only inside `run_control_window`.
2. Replace the `__main__` block with a `main()` shaped like this (adapt names):
   ```python
   def main(argv):
       mode = control_core.pick_run_mode(getattr(sys, "frozen", False), argv, os.environ)
       setup_log_file()                                   # see step 4
       port = instance_probe.find_running_instance(range(PORT, PORT + 10))
       if port:                                           # already running: just open it
           webbrowser.open(f"http://localhost:{port}"); return
       sweep_deleting(TOURS_DIR)                          # card A4
       server = create_http_server(); port = server.server_address[1]
       print(f"StreetView Studio v{APP_VERSION} running at http://localhost:{port}")
       if mode == "window":
           try:
               import control_window
           except ImportError as error:                   # no tkinter: fall back, never crash
               print(f"No control window available ({error}); running headless."); mode = "headless"
       if mode == "window":
           threading.Thread(target=server.serve_forever, daemon=True).start()
           try:
               control_window.run_control_window(server, port, TOURS_DIR, job_is_active, jobs.CANCEL.set,
                                                 on_ready=set_folder_picker)       # card W2
           except Exception:                              # Tk failed after the server started: keep serving, log it
               import traceback; traceback.print_exc()
               while True: time.sleep(3600)
           return
       if getattr(sys, "frozen", False) or os.environ.get("STUDIO_OPEN_BROWSER") == "1":
           threading.Thread(target=webbrowser.open, args=(f"http://localhost:{port}",), daemon=True).start()
       try:
           server.serve_forever()
       except KeyboardInterrupt:
           server.shutdown(); server.server_close()

   if __name__ == "__main__":
       main(sys.argv[1:])
   ```
   `job_is_active()` reads `jobs.job_status["active"]` while holding `jobs.JOB_LOCK`.
3. Run modes (`pick_run_mode`): `--headless` or `STUDIO_HEADLESS=1` always wins; `--window` forces the window; otherwise **frozen → window, plain `python server.py` → headless**. Headless must work with no tkinter installed (G3) and print the URL and "Press Ctrl+C to stop".
4. `setup_log_file()`: if `sys.stdout` or `sys.stderr` is `None` **or** the app is frozen, open `studio.log` next to the exe (`BASE_DIR`, UTF-8, line-buffered), rotate at startup (if > 1 MB rename to `studio.log.1`, replacing an older `.1`), and assign it to `sys.stdout` and `sys.stderr`. Never write to the log from the viewer path; never log full request bodies.
5. `build_exe.bat`: add `--noconsole --copy-metadata streetlevel --hidden-import control_window --hidden-import control_core --hidden-import ui_bridge --hidden-import instance_probe` to the existing command (keep `--onefile --add-data "studio;studio" --noconfirm --clean`). If you add `--noconsole`, remember **the dashboard URL is no longer visible anywhere except the control window**.
6. The control window: shows `Status`, `Address`, `Tours folder`, a `job running` line, `Open in Browser`, `Quit`; opens the browser once at start; the X button behaves exactly like `Quit`; `Quit` while a job is running asks first (`control_core.quit_warning`), then calls `jobs.CANCEL.set()`, then `control_core.stop_server` (shutdown from another thread, with a timeout) and exits.
**Don't:** import tkinter anywhere except `control_window.py`; show the window in headless mode; start two servers for one Tours Directory; bind to anything but `127.0.0.1`; leave a process running after Quit; open the browser when a second instance is detected **and** `--headless` was passed.
**Done-when:** automated: `ControlCoreTests` (3) and `test_control_window_smoke.py` (5, uses a **fake** tkinter and proves argument order, the Quit/X/decline paths and that the folder dialog runs on the Tk thread) pass, and `import server` works with tkinter blocked. **Owner checks on Windows (not verifiable in this spec's sandbox):** (1) double-click the new exe → no black console; the control window shows "Running" and `http://localhost:8080`; (2) `Open in Browser` opens the dashboard; (3) double-click the exe again → no second control window, the dashboard opens; (4) `Quit` when idle → the window closes and `netstat -ano | findstr :8080` shows nothing, Task Manager shows no `StreetViewStudio.exe`; (5) start a download, press `Quit` → a question appears; answering No keeps everything running, Yes stops it, and the downloaded images are still there and the job can be resumed; (6) `studio.log` appears next to the exe and records the start line; (7) `python server.py` in a terminal still runs headless and `--window` shows the window.

### W2 — Folder picker through the control window
**Files:** `server.py`, `studio/studio.js` (~1459).
**Problem:** the current picker creates a second `tk.Tk()` inside an HTTP request thread. With a control window already owning Tk on the main thread that is undefined behaviour (Tk is single-thread).
**Do:**
1. Module global `FOLDER_PICKER = None`. `set_folder_picker(fn)` (passed as `on_ready` in W1) stores the thread-safe `pick_folder(initialdir)` that `control_window` provides (it runs `filedialog.askdirectory` on the Tk thread through `UiBridge`).
2. In `GET /api/browse-folder`: if `FOLDER_PICKER` is set → `selected = FOLDER_PICKER(TOURS_DIR)`; `TimeoutError`/`RuntimeError` (window closed, no answer in 5 min) → 500 `{"error":"Folder picker unavailable: …"}`. If it is `None` (headless): try the **old** in-thread Tk code (it works today for `python server.py` on a desktop); on `ImportError` return **501** `{"ok":false,"error":"A folder dialog is not available here. Type the path instead.","code":"picker_unavailable"}`.
3. `GET /api/config` adds `"capabilities": {"folder_picker": <bool>}` — true when `FOLDER_PICKER` is set, or tkinter is importable (check with `importlib.util.find_spec("tkinter")`, which does not import it).
4. `studio.js`: if `capabilities.folder_picker` is false, hide the `Browse…` button and keep the text field. Handle a 501 by showing the message.
**Don't:** call any Tk function from a request thread when the window exists; hold `FOLDER_PICKER_LOCK` while waiting forever (the bridge call has a timeout); allow two dialogs at once (keep the lock).
**Done-when:** `test_v41_core.py` `Bridge` tests (2) and the folder-dialog test in `test_control_window_smoke.py` pass; with no tkinter: `/api/browse-folder` → 501 and `/api/config` says `folder_picker:false`; owner check on Windows: Browse opens a folder dialog **in front of** the dashboard, picking a folder fills the field, cancelling changes nothing, and closing the control window while the dialog is open does not hang the browser (it receives an error).

### W3 — Mobile responsiveness (dashboard and viewer)
**Files:** `studio/index.html`, `studio/viewer.html`, `studio/v41_ui.css` (already linked in U1), new `studio/mobile_viewer.css`.
**Problem (F12, measured):** the viewer control bar is 680 px wide; at 320–600 px Back/Forward are off-screen; sideways phones overlap panels; touch targets are small. Dashboard controls were 28–38 px high.
**Do:**
1. Copy `mobile_viewer.css`; in `viewer.html` add `<link rel="stylesheet" href="mobile_viewer.css">` **after** `viewer.css`. Viewport meta already exists (F18).
2. `v41_ui.css` (U1) already contains the touch rules for the dashboard (`@media (pointer: coarse)`: controls ≥ 44 px, inputs 16 px). Make sure it is linked in `index.html`.
3. What the viewer CSS does (so the reviewer knows what to look for): ≤ 720 px width → two-row grid bar (Back / Autopilot / Forward on row 1; Speed / Sway / Map / Sound on row 2), floating panels lifted above the bar; short landscape → single compact row with route map and step-minimap moved clear of the bar and the top HUD; touch devices → HUD buttons 40 px, bar buttons 44 px; reduced-motion respected. **Desktop (> 720 px wide, tall) is deliberately unchanged.**
4. No JavaScript change is needed; the route-map canvas is sized from CSS by `resizeRouteMap` (viewer.js ~720–745).
**Don't:** change `viewer.js` logic, the Pannellum config or `tour_data.json`; add a framework; hide features on mobile (everything stays reachable).
**Done-when:** measured with `tools/mobile_layout_check.js` (fixture = viewer HUD with every optional control visible and a long Bengali title, i.e. the worst case): **before** (empty CSS) Back/Forward are off-screen at 320, 360, 390 and 600 px and the bar overlaps the map in landscape; **after** `mobile_viewer.css`: horizontal scroll 0, no control off-screen, no bar control < 44 px, no clipped button text, the speed selector's text fits, and the only reported overlap is the transient sound/sway toast over the route map (by design) at 320, 360, 390, 600, 740×360 and 844×390; desktop 1280×720 reports no change. Real-phone owner check: open a tour on Chrome for Android (portrait and landscape): all seven bar controls reachable with a thumb, route map and minimap do not cover the bar, the tour plays and the step counter updates. *Not verified here:* real GPU rendering and the phone's `MAX_TEXTURE_SIZE` (see X2).

---

## 12. Cards — Group X: Extras (optional; after the core is stable)

### X1 — `--viewer-only` read-only mode
**Files:** `server.py`, `studio/studio.js`, `studio/v41_ui.css`.
**Purpose:** a phone/tablet/family PC can play and browse tours with **no way to change or delete anything**, even by a wrong tap or a crafted request.
**Do:**
1. `READ_ONLY = "--viewer-only" in sys.argv or os.environ.get("STUDIO_VIEWER_ONLY") == "1"`.
2. In `do_POST`, immediately after `request_allowed()`: if `READ_ONLY` → 403 `{"ok":false,"error":"Viewer-only mode: changes are disabled.","code":"read_only"}` for **every** POST. In `do_GET`: `/api/browse-folder` and `/api/catalog/export` stay allowed only if they do not change anything (browse-folder → 403 in this mode; export is allowed).
3. `/api/config` capabilities include `"read_only": true`; at start-up print "Viewer-only mode".
4. `studio.js`: when `capabilities.read_only` is true add class `read-only` to `<body>`; CSS hides the download/scan/historical-route forms and every item/button except `Open Viewer`, search and collapse. The catalog panel shows only Export.
5. Catalog auto-sync (A2) and `sweep_deleting` (A4) must **not run** in this mode (no writes at all).
**Don't:** rely on hidden buttons for safety (the 403 is the safety); bind to anything but `127.0.0.1`.
**Done-when:** with `--viewer-only`: every POST endpoint returns 403 (test iterates all paths in `do_POST`); `/api/tours`, `viewer.html`, `tour_data.json` and the viewer's own GET calls (`/api/config`, `/api/tour-siblings`, `/api/audio`) work (the viewer uses GET only — verified in `viewer.js`); no file in the Tours Directory changes (mtime check); the dashboard shows no write controls.

### X2 — Termux quick start (view tours from a phone)
**Files:** new `docs/TERMUX.md`, new `requirements.txt` (none exists on v4-dev), optional `termux_start.sh`.
**Scope (decision O4):** **viewer-only** on Termux. Downloading on Termux is not promised: `pyexiv2`, `numpy` and `Pillow` may not install there.
**Do:** `requirements.txt` listing the real dependencies with comments (`streetlevel==0.13.0`, `Pillow`, `requests`, `numpy`, `pyexiv2`); `docs/TERMUX.md`: `pkg install python`, copy/clone the app and the Tours folder, `python server.py --viewer-only`, open `http://localhost:8080` in Chrome, how to keep it running (`termux-wake-lock`), how to stop (Ctrl+C), how to free the port, and the limits below. `termux_start.sh`: `cd` to the app folder, `exec python server.py --viewer-only`.
**Don't:** claim the downloader works on Termux; tell people to expose the server to Wi-Fi (LAN sharing is rejected); write the tour data inside the app folder.
**Done-when (owner, on the phone):** viewer-only starts with only the Python standard library installed (G3 proves this on a PC); a 2–3 GB tour folder copied to the phone opens; the viewer is usable (W3). **Measure** the phone's maximum texture size by opening the viewer's browser console and running `document.createElement('canvas').getContext('webgl').getParameter(3379)`; if it is 4096, the app's 8K panoramas cannot be shown at full size on that phone (the tour still plays; textures are scaled by the browser). Record the number in `docs/TERMUX.md`.

### X3 — Android family viewer (decision card — nothing to build yet)
Goal: family members play archived tours on Android **without Termux**. Options to put in front of the owner, with the facts that decide it:
| Option | What it is | Main problem found |
|---|---|---|
| **A. Static viewer page + a tiny local web server app** | Package `studio/` viewer files and the tours, serve them from `http://localhost` inside the app | Needs an Android project and a signed APK; maintenance burden |
| **B. WebView wrapper loading `file://`** | An APK opening `viewer.html` from storage | Pannellum loads `tour_data.json` and images with XHR/fetch; `file://` blocks that in WebView by default, and enabling file access is discouraged by Google |
| **C. Keep Termux but one-tap start** (X2) | Shortcut widget runs `termux_start.sh`, then opens Chrome | Easiest; every family phone still needs Termux installed |
| **D. Share via a normal desktop/laptop only** | Do nothing on Android | Simplest |
Recommendation: build X1 and X2 first, test them with one real family phone, then decide. **Do not start X3 without the owner's answer.**

---

## 13. Card Z1 — Docs and final verification (last)

**Files:** `README.md`, `USER_GUIDE.md`, `ARCHITECTURE.md`, `docs/BUILD_SPEC_v4.0.md` (reference), `CHANGELOG` (if present).
**Do (only after every card you shipped is merged and tested):**
1. `ARCHITECTURE.md`: new modules (`catalog_core`, `tour_removal`, `place_update`, `version_info`, `request_utils`, `instance_probe`, `control_core`, `control_window`, `ui_bridge`), the lock order `JOB_LOCK → CATALOG_LOCK`, the catalog file and its derived-state rule, the endpoint table of §5.3, the run modes.
2. `USER_GUIDE.md` (plain language, owner-facing): the `⋯` menu, search, collapsing, **Offload vs Delete Permanently vs Remove from Catalog** with the `DELETE TOUR` rule and "copy your folder to the cloud *before* offloading", Update / Check New Years, catalog Export/Import, Windows control window, Termux viewer-only, phone viewing tips.
3. `README.md`: version 4.1.0, `--headless`, `--window`, `--viewer-only`.
4. Delete nothing from `docs/reference_code/`; add "superseded by `tests/`" where relevant.
**Don't:** document anything that was not implemented and tested; invent screenshots.
**Done-when:** the whole checklist in §15 is green or each failure is listed as a known limit.

---

## 14. Edge cases (already decided — do not re-decide while coding)

| Area | Case | Decision |
|---|---|---|
| Catalog | `catalog.json` missing | State `missing`; the first sync creates it. Offload/delete work (they create it when needed). |
| Catalog | Damaged (truncated, not JSON, wrong shape, bad version) | State `damaged`; never overwritten; offload/delete/import/sync refuse with 409 `catalog_damaged`; banner + `Repair` moves it aside. |
| Catalog | Catalog from a **newer** app version (`catalog_version` > 1) | Treated as damaged (not silently downgraded). |
| Catalog | Two entries that differ only by case / Unicode form | One entry (`catalog_key` = NFC + `normcase`). |
| Catalog | Tours Directory changed in settings | A different catalog (it lives in the folder). Use Export/Import to carry it. |
| Catalog | Folder copied back from the cloud | Derived state flips to on-disk; the next sync records `restored_at`; `backup_note` kept. |
| Catalog | Hand-renamed folder (outside the app) | Appears as a new on-disk tour + the old key as offloaded; the owner can `Remove from Catalog` the stale one. Documented in the guide. |
| Catalog | Entry for a tour **being deleted** while a listing runs | Locks serialise; listing sees one consistent state. |
| Removal | Folder contains read-only files | Handled (`two_phase_remove` clears the read-only bit, retries). |
| Removal | Crash between rename and rmtree | Hidden `.deleting-*` folder swept at next start; never listed. |
| Removal | `name` is a symlink / junction | 409 `not_a_tour`; nothing followed. |
| Removal | Window closes while the dialog is open | Request gets an error; nothing deleted. |
| Removal | Typed phrase with trailing space / paste with newline | Edge whitespace forgiven by trimming; case and inner spaces must match. |
| Update | Place has only offloaded years | Works from catalog links (Y1). |
| Update | Saved route has no `via` | Sample ≤ 8 points from the saved route (`sampled_route`); warn when only endpoints exist. |
| Update | New scan follows a different road | `similarity.status = "changed"` → warning + explicit tick; server still refuses to touch existing folders. |
| Update | A year exists but is incomplete | Greyed with "use Resume / Repair"; never re-downloaded here. |
| Update | `scan_id` expired (24 h) | Existing 404 message; scan again. |
| Update | Place renamed on disk (folder renamed) | Grouping uses `tour_info.place_name`, not the folder name; new years use the saved `place_name`. |
| Version | Viewing / listing / verifying | Never writes. Tested by comparing `st_mtime_ns`. |
| Version | Old tours (v1–v4) | Open unchanged; stamped only when the app modifies them, and never given a made-up `created_with_version`. |
| Search | Bengali digits, Bengali IME composition, NFD/NFC | Covered by `search_core.js` tests and the `isComposing` rule. |
| Security | `Host`/`Origin` not localhost | 403 (existing). |
| Security | Body > 1 MB / not an object | 413 / 400. |
| Security | Notes/place names containing `<script>` | Shown with `textContent` only (reference components tested for this). |
| Windows | Paths with spaces, non-ASCII names, `MAX_PATH` | Use `os.path`; catalog keys are folder names, not paths; long paths are not specially handled (existing behaviour). |
| Mobile | Zen mode hides the HUD | A touch wakes it (existing); first tap on a hidden control only wakes the HUD. |

---

## 15. Final verification checklist (run by the owner/Gemini at the end)

Automated (all must pass):
- `python -m unittest discover -s tests -t .` → repo tests + the new tests for G1, G2, G3, A1–A5, Y1, Y4, X1.
- `cd docs/reference_v4_1 && python -W ignore -m unittest test_v41_core test_control_window_smoke` → **43** tests (38 + 5; 1 skipped when run as root).
- `node docs/reference_v4_1/test_search_core.js` → all assertions.
- Optional (needs puppeteer-core + Chrome): `node docs/reference_v4_1/tools/ui_component_check.js` (36 checks), `tools/dashboard_layout_check.js`, `tools/mobile_layout_check.js`.

Manual (owner), after building the Windows exe:
1. Fresh folder with 3 tours → dashboard lists them; `catalog.json` appears; **no tour file changed** (compare file dates/hashes before and after opening the dashboard and a viewer).
2. `⋯` menu on every card; `Resume / Repair` visible on an incomplete tour.
3. Search `2022`, `২০২২`, a place, a note word; offloaded cards appear in results.
4. Collapse the whole section and one place; reload; state remembered.
5. **Offload a copy** of a tour: typed-confirm needed; folder gone; card shows "Offloaded / Not on Disk"; Export the catalog, delete `catalog.json`, Import → the card returns.
6. Delete Permanently on a copy → folder and entry gone. Remove from Catalog on an offloaded card → only the entry goes.
7. Update / Check New Years on a saved place (needs internet): no link typing; existing years greyed; a new year (if any) lands in the same group; old folders unchanged (hashes).
8. Control window checks (W1) and folder picker (W2).
9. Phone: viewer portrait/landscape (W3); Termux viewer-only (X2) if built.

---

## 16. What was **not** verified when writing this spec (be honest in reports)

- Windows: the PyInstaller `--noconsole` build, `--copy-metadata`, the real tkinter control window and folder dialog (only a **fake-tkinter** logic smoke test exists), double-launch behaviour, antivirus reactions.
- Real phones and Termux: installs, performance, `MAX_TEXTURE_SIZE` (the headless Chrome used here crashed on the full viewer page with software GL; layout was measured on a script-less fixture instead).
- Live Google Street View data: scan/download against the network, how often the road trace changes, real `via` behaviour.
- Real GPU smoothness of the viewer on mobile.
- The Android WebView/APK options (X3) — facts listed come from design reasoning, not from a built prototype.
- Behaviour with cloud-sync clients (Drive/OneDrive) touching `catalog.json` while the app writes it (the write is atomic via rename, but a sync client holding the file can make `os.replace` fail on Windows; `save_catalog` raises `OSError` and the operation reports it — retry is the owner's action).

## 17. Non-goals for v4.1.0
LAN/Wi-Fi sharing; accounts, cloud upload from the app, paid APIs; ZIP import/export; a second folder picker; replacing Pannellum; changing `tour_data.json`; automatic scheduled update checks; recording "last checked" dates (O7); Android APK (X3 is a decision card); making the `/api/tours` listing faster (F5 is a known cost, only *not worsened*).

---

## Appendix A — Prompt template for Gemini → Copilot (one card)

```
You are the Builder. Implement ONLY card <ID> of BUILD_SPEC_v4.1.md for StreetView Studio (branch v4-dev).
Rules: (paste §1.1). Reference code: docs/reference_v4_1/<files named in the card>.
Card text: (paste the whole card).
When finished reply with: 1) files changed, 2) tests added/run + exact output summary,
3) each "Done-when" line marked PASS / FAIL / NOT RUN (say why), 4) anything you were unsure about.
Do not start another card.
```
