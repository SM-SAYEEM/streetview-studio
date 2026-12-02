# docs/reference_v4_1 — tested reference code for BUILD_SPEC_v4.1.md

Copy a file to the place named in its card; do not edit it while copying. Python files go to the repo root, JS/CSS to `studio/`.

| File | Card | Purpose | Tested by |
|---|---|---|---|
| `version_info.py` | G1 | app/schema version, `stamp_info()` (write-time only) | `test_v41_core.py` · Versions (7) |
| `request_utils.py` | G2 | safe JSON body reader, text field validator | · Body (2) |
| `instance_probe.py` | G2, W1 | `/api/ping` payload, find a running instance | · Probe (1) |
| `lazy_imports.patch` | G3 | start without tkinter / PIL / numpy / requests / streetlevel / pyexiv2 | applied to a fresh `v4-dev@df79814` checkout; import with all packages blocked; HTTP probe; 62 repo tests pass |
| `catalog_core.py` | A1–A5 | `catalog.json` load/save/clean/merge/rename/remove/split | · Catalog (12) |
| `tour_removal.py` | A4 | confirm phrase, recognized-folder check, two-phase removal, startup sweep | · Removal (7) |
| `place_update.py` | A2, Y1, Y4 | `place_key`, `synthesize_link`, `route_similarity`, `existing_years` | · Place (4) |
| `control_core.py` | W1 | run-mode choice, status/quit texts, `stop_server` | · ControlCoreTests (3) |
| `control_window.py` | W1, W2 | Tk control window (**skeleton**) | `test_control_window_smoke.py` (5, **fake** tkinter — not real Tk) |
| `ui_bridge.py` | W2 | run a callable on the Tk thread from a request thread | · Bridge (2) |
| `actions_menu.js` | U1 | portal `⋯` menu (keyboard, flip, bottom sheet) | `tools/ui_component_check.js` |
| `ui_state.js` | U2 | collapse state in localStorage (`forceOpen` for search) | `tools/ui_component_check.js` |
| `search_core.js` | U3 | search normalisation (Bengali digits, NFKC, AND words) | `test_search_core.js` (node) |
| `typed_confirm.js` | U5 | type-`DELETE TOUR` modal | `tools/ui_component_check.js` |
| `v41_ui.css` | U1–U6, W3 | theme-matching CSS (menu, toggles, modal, badge, touch sizes) | `tools/*_check.js` |
| `mobile_viewer.css` | W3 | viewer HUD fix for ≤720 px and short landscape | `tools/mobile_layout_check.js` |

## Run
```
# Python (38 + 5 tests; 1 skipped when run as root)
cd docs/reference_v4_1 && PYTHONDONTWRITEBYTECODE=1 python -W ignore -m unittest test_v41_core test_control_window_smoke
# JS search logic
node test_search_core.js
# Browser checks (optional): npm i puppeteer-core ; CHROME=/path/to/chrome
node tools/ui_component_check.js        # 36 checks
node tools/dashboard_layout_check.js
node tools/mobile_layout_check.js mobile_viewer.css after
```
The `tools/*` fixtures link `../../../studio/*.css`, so they work when this folder sits at `docs/reference_v4_1/` inside the repo.

## Not tested here
Real tkinter / Windows exe, real phones, live Google data (see BUILD_SPEC_v4.1.md §16).
