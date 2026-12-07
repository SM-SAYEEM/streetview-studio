# StreetView Studio v4.1.1

![Version](https://img.shields.io/badge/version-v4.1.1-blue)

An offline-first desktop web studio for archiving historical Google Street View 360° panoramas along any route at the resolution available for each panorama (up to 13K/16K) and exploring them in a browser-based virtual driving viewer.

Project website: [https://sm-sayeem.github.io/streetview-studio/](https://sm-sayeem.github.io/streetview-studio/)

**Created by:** Md Sayeem Sheikh  

---

## Story & Motivation
Google Street View imagery can change, be blurred, or disappear after road reconstruction or privacy updates. **StreetView Studio** was built to preserve the earliest available 2022 Street View memories of village roads without expensive cameras or paid software.

It turns a saved road stretch into an offline virtual road trip with autopilot, compass-locked transitions, and a clean screenshot mode.

---

## Quick Download & Setup (For Non-Coders)

You do **not** need to know programming or Git to use this tool:

1. **Windows 10/11 (64-bit / x64):** Download the pre-built **`StreetViewStudio.exe`** from [**v4.1.1**](https://github.com/SM-SAYEEM/streetview-studio/releases/tag/v4.1.1), then double-click it. The app opens in your browser automatically.
   > Because this open-source PyInstaller executable is unsigned, Windows SmartScreen may show “Windows protected your PC” on first launch. If you downloaded it from the [official GitHub release](https://github.com/SM-SAYEEM/streetview-studio/releases/tag/v4.1.1), choose **More info** → **Run anyway**. Windows Defender may also flag or quarantine a new build; in Windows Security → **Virus & threat protection** → **Protection history**, review the detection and choose **Allow on device** or **Restore** only after confirming the file came from the official release. Do not disable Defender globally.
2. **Run from source:** Download **`Source code (zip)`** from the [**Releases page**](https://github.com/SM-SAYEEM/streetview-studio/releases), or use **Code -> Download ZIP** on the [repository home page](https://github.com/SM-SAYEEM/streetview-studio), then extract it anywhere on your PC.
3. **Install Python:** For source mode, install **Python 3.8+** *(make sure to check **"Add python.exe to PATH"** during installation)*.
4. **Install Desktop Source Dependencies:** `requirements.txt` pins `streetlevel==0.13.0` and lists the downloader dependencies. On Windows PowerShell, from the project folder run:
   ```powershell
   $env:PYFRPC_NOEXT="1"; python -m pip install -r requirements.txt
   ```
   On Linux / macOS, run `python -m pip install -r requirements.txt`. For Termux viewer-only mode, skip dependency installation; it uses Python's standard library.
5. **Launch the source version:**
   - **Windows:** Double-click **`Launch_Studio.bat`** for the headless server, or run `python server.py --window` for the native control window. Use `python server.py --headless` to explicitly run in a terminal.
   - **Linux / macOS:** Run `python server.py` and open the URL printed in the terminal.
   - **Android (Termux):** Run `python server.py --viewer-only` to open existing tours read-only. See the [Termux guide](docs/TERMUX.md) or [the GitHub copy](https://github.com/SM-SAYEEM/streetview-studio/blob/main/docs/TERMUX.md).

---

## Need Help Setting Up? Copy & Paste This Prompt into Any AI!

If you are unsure how to set this up on your specific device (Windows, Mac, Linux, or Android Termux), copy the prompt below and paste it into **Gemini, ChatGPT, or Claude**:

> *"I want to set up and run the open-source project **StreetView Studio** (`https://github.com/SM-SAYEEM/streetview-studio`) on my device. My operating system is **[Write Windows / Mac / Linux / Android Termux here]**, and I currently have **[mention if Python is installed or not]**. Please read the repository structure and `ARCHITECTURE.md` / `README.md` guidelines (especially the Windows `PYFRPC_NOEXT="1"` flag for `streetlevel`) and guide me step-by-step in simple language on how to download, install, and run it."*

---
## Screenshots

| 360° Virtual Driving Viewer | Native Desktop Control Window |
| :---: | :---: |
| ![360 Viewer](docs/screenshots/viewer.png) | ![Control Window](docs/screenshots/control-window.png) |

| Dashboard & Route Scanner | Saved Tours Library & Offline Catalog |
| :---: | :---: |
| ![Dashboard Upper](docs/screenshots/dashboardUpper.png) | ![Dashboard Lower](docs/screenshots/dashboardLower.png) |

| Update / Check New Years | Historical Route Map Preview |
| :---: | :---: |
| ![Update Route](docs/screenshots/updateRoute1.png) | ![Route Map](docs/screenshots/updateRoute2.png) |

| Actions Menu & Safe Removal | Settings & Ambient Audio |
| :---: | :---: |
| ![Actions Menu](docs/screenshots/updateRoute3.png) | ![Settings](docs/screenshots/customSettings.png) |

## Key Features

### 1. Path Scanner & Storage Estimator
- Paste the **Start** and **End** Google Maps Street View URLs to automatically trace the road graph (`pano.links`), calculate the total number of panoramas, and estimate disk space before downloading. The end panorama is included automatically when available. Zoom 5 downloads the largest tier offered per panorama (up to 13K/16K); lower quality tiers are Zoom 4 (~6K) and Zoom 3 (~3K).
- Download the entire route or set a custom image count limit.

### 2. Tour Library, Search & Offline Catalog
- Open the **⋯** actions menu on a tour for **Trim (−)**, **Offload / Remove from Disk (Keep in Catalog)**, and **Delete Permanently (Disk + Catalog)**, alongside other tour actions.
- Offload keeps a record in the local `tours/catalog.json` after removing the tour folder from this disk. Back up the folder elsewhere before offloading. Both Offload and Delete Permanently require the exact `DELETE TOUR` confirmation. Removing an already-offloaded entry from the catalog does not delete files.
- Search the library instantly by place, year, route note, and backup note; Bengali digits match their ASCII equivalents.
- **Catalog Export/Import** moves catalog records between libraries. Import merges entries and keeps local entries.
- **Update / Check New Years** scans a saved historical route for additional capture years without re-entering the route.

### 3. Smart Tour Manager & Junction-Aware Extend
- **Organized Library:** Keep multiple road segments in isolated folders with instant **Rename** and **View End Point on Map** links.
- **Smart Extend (+):** Resume and append more panoramas from the end of any saved route—with an optional **Target End Link** to guide turns at 3-way junctions.

### 4. Cinematic Virtual Driving Viewer
- **Compass-Locked Camera:** Preserves your real-world compass direction across panorama jumps so looking left, right, or straight ahead feels seamless.
- **Smooth Forward Zoom Transition:** Simulates forward road motion during step transitions.
- **Autopilot (Cruise Mode):** Hands-free playback with adjustable speeds (`Slow 4s`, `Normal 2.5s`, `Fast 1.5s`) while allowing live steering.
- **5-Second Zen Mode:** Automatically fades out all HUD controls and cursor after 5 seconds of inactivity for an unobstructed, video-like view and clean screenshots.
- **Scrollable Step Minimap:** Notion-style vertical tick bar on the right edge for instant random-access jumps across long routes.
- **Mobile fullscreen navigation:** Double-tap the upper half to move forward or the lower half to move backward.

### 5. Native Desktop Control & Read-Only Viewer
- On Windows, the standalone app provides a native control window with **Open in Browser** and **Quit**. Source users can request it with `python server.py --window`; `--headless` forces terminal mode. Launching again detects the running local instance instead of starting another server.
- `python server.py --viewer-only` serves tours without enabling changes. This mode is suitable for Termux and uses only the Python standard library; follow the [Termux guide](docs/TERMUX.md).

### 6. Dynamic Glassmorphism Dashboard
- Drop any custom landscape images into `studio/backgrounds/` (no renaming needed) for a smooth background slideshow, with automatic fallback to your archived tour panoramas.

---

## Keyboard Shortcuts (Viewer)

| Key | Action |
| :--- | :--- |
| `W` / `PageUp` | Move forward along the road |
| `S` / `PageDown` | Move backward along the road |
| `A` / `D` / `Left Arrow` / `Right Arrow` | Turn the camera view left / right |
| `Up Arrow` / `Down Arrow` | Tilt the camera view up / down |
| `Home` / `End` | Jump to the first / last panorama |
| `Space` | Play / pause Autopilot |
| `F` | Toggle Fullscreen |
| `+` / `=` / `NumpadAdd` | Smoothly zoom in |
| `-` / `NumpadSubtract` | Smoothly zoom out |
| `0` | Reset zoom to 100° |
| `M` | Show / hide the route mini-map |
| `N` | Toggle ambient sound |
| `H` | Toggle HD / 8K master view |
| `L` | Toggle Scenic Look-Around (Sway; motion runs during Autopilot) |
| `C` | Toggle year comparison when another year is available |
| `K` / `/` / `?` | Toggle the keyboard shortcuts help |
| `Escape` | Close the keyboard shortcuts help |

---

## Project Architecture
For developers looking to extend this project, refer to [`ARCHITECTURE.md`](ARCHITECTURE.md) for the technical blueprint, REST API contracts, and platform-specific packaging details.

---

## Credits & License
- **Conceived, Designed & Built by:** **Md Sayeem Sheikh**
- **Powered by:** Python Standard Library, [`streetlevel`](https://github.com/sk-zk/streetlevel), [`Pannellum`](https://pannellum.org), and [`pyexiv2`](https://github.com/LeoHsiao1/pyexiv2)
- Licensed under the **MIT License** — free to use, modify, and share.
- **Default Ambient Audio:** Royalty-free background track (`default_ambient.mp3`) by AtlasAudio

**100% Local & Private:** Runs strictly on localhost—all downloaded panoramas, catalogs, and settings stay on your own device and are never sent to any external server.

Disclaimer: StreetView Studio is an independent open-source tool and is not affiliated with, endorsed by, or sponsored by Google LLC. "Google" and "Google Street View" are trademarks of Google LLC. Users are responsible for complying with Google's Terms of Service when downloading imagery.
